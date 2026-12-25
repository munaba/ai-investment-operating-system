"""DecisionBriefService: a stored verdict on whether one symbol is actionable now.

It reads the latest ranking snapshot, asks ``DecisionBriefPolicy`` whether a plan
is allowed, and lets ``RiskManagementService`` compute stop, target and size.
Only a ``SUCCESS`` brief carries a plan. A brief never creates an order.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from Business.decision_brief_policy import DecisionBriefPolicy
from Database.models import DecisionBrief, RankingSnapshot
from Repository.persistence.decision_brief_repository import DecisionBriefRepository
from Repository.persistence.snapshot_repository import SnapshotRepository
from Services.metadata_keys import MetadataKeys
from Services.risk_management_service import RiskManagementService
from Services.service_context import ServiceContext

STATUS_SUCCESS = "SUCCESS"
STATUS_NO_TRADE = "NO_TRADE"
STATUS_DATA_STALE = "DATA_STALE"
STATUS_DATA_ERROR = "DATA_ERROR"
STATUS_INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
STATUS_ANALYSIS_FAILED = "ANALYSIS_FAILED"
STATUS_RISK_REJECTED = "RISK_REJECTED"
STATUS_POLICY_BLOCKED = "POLICY_BLOCKED"

ALL_STATUSES = frozenset(
    {
        STATUS_SUCCESS,
        STATUS_NO_TRADE,
        STATUS_DATA_STALE,
        STATUS_DATA_ERROR,
        STATUS_INSUFFICIENT_DATA,
        STATUS_ANALYSIS_FAILED,
        STATUS_RISK_REJECTED,
        STATUS_POLICY_BLOCKED,
    }
)


@dataclass(frozen=True)
class RiskInputs:
    """Risk settings the caller must supply; none of them has a default.

    ``entry_price`` is the current price per share. The three percent fields are in
    percent. ``account_balance`` is the balance used to size the position.
    """

    entry_price: float
    stop_loss_percent: float
    take_profit_percent: float
    risk_per_trade_percent: float
    account_balance: float


class DecisionBriefService:
    """Creates, stores and reads briefs."""

    def __init__(
        self,
        snapshot_repository: SnapshotRepository,
        decision_brief_policy: DecisionBriefPolicy,
        risk_service: RiskManagementService,
        brief_repository: DecisionBriefRepository,
    ) -> None:
        self._snapshot_repository = snapshot_repository
        self._decision_brief_policy = decision_brief_policy
        self._risk_service = risk_service
        self._brief_repository = brief_repository

    def generate_brief(
        self,
        symbol: str,
        *,
        risk_inputs: Optional[RiskInputs] = None,
    ) -> DecisionBrief:
        """Create, store and return a brief for ``symbol``.

        A missing snapshot, stale data or a risk rejection is stored as a brief with that
        status, not raised. Without ``risk_inputs`` an actionable snapshot becomes
        ``POLICY_BLOCKED``, because prices and sizes are never guessed.

        Raises:
            RepositoryError: If the database fails.
        """
        symbol = symbol.upper()
        generated_at = datetime.now(timezone.utc).isoformat()

        snapshot = self._latest_snapshot(symbol)
        gate = self._decision_brief_policy.evaluate(snapshot)

        if gate.blocked_status is not None:
            return self._persist(
                symbol=symbol,
                generated_at=generated_at,
                status=gate.blocked_status,
                source_snapshot_id=snapshot.snapshot_id if snapshot is not None else None,
                reason=gate.reason,
            )

        # The snapshot is fresh, successful and a BUY. A plan still needs real risk inputs.
        assert snapshot is not None  # gate.blocked_status is None implies a snapshot exists

        if risk_inputs is None:
            return self._persist(
                symbol=symbol,
                generated_at=generated_at,
                status=STATUS_POLICY_BLOCKED,
                source_snapshot_id=snapshot.snapshot_id,
                reason=(
                    "Snapshot is actionable (BUY, fresh data) but no risk parameters were "
                    "supplied -- entry/stop/target/position-size are never invented. Supply "
                    "--stop-loss-pct/--take-profit-pct/--risk-pct/--balance to price a plan."
                ),
            )

        risk_result = self._run_risk_service(risk_inputs)

        if not risk_result.success:
            return self._persist(
                symbol=symbol,
                generated_at=generated_at,
                status=STATUS_RISK_REJECTED,
                source_snapshot_id=snapshot.snapshot_id,
                reason=risk_result.message or "RiskManagementService rejected this trade.",
            )

        data = risk_result.data or {}
        return self._persist(
            symbol=symbol,
            generated_at=generated_at,
            status=STATUS_SUCCESS,
            source_snapshot_id=snapshot.snapshot_id,
            reason=None,
            entry_price=risk_inputs.entry_price,
            stop_loss_price=data.get(MetadataKeys.STOP_LOSS_PRICE),
            take_profit_price=data.get(MetadataKeys.TAKE_PROFIT_PRICE),
            risk_amount=data.get(MetadataKeys.RISK_AMOUNT),
            position_size=data.get(MetadataKeys.POSITION_SIZE),
            risk_reward_ratio=data.get(MetadataKeys.RISK_REWARD_RATIO),
        )

    def get_latest_brief(self, symbol: str) -> Optional[DecisionBrief]:
        """Return the last stored brief as it is, or None. Never creates a new one."""
        return self._brief_repository.get_latest_for_symbol(symbol.upper())

    def _latest_snapshot(self, symbol: str) -> Optional[RankingSnapshot]:
        """Return the snapshot of ``symbol`` from the most recent scan, or None."""
        for row in self._snapshot_repository.list_latest():
            if row.symbol.upper() == symbol:
                return row
        return None

    def _run_risk_service(self, risk_inputs: RiskInputs):
        started_at = time.monotonic()
        context = ServiceContext(
            agent_name="decision_brief_service",
            provider_name="none",
            request_id=f"decision-brief-{started_at}",
            user_input="",
            metadata={
                MetadataKeys.ENTRY_PRICE: risk_inputs.entry_price,
                MetadataKeys.STOP_LOSS_PERCENT: risk_inputs.stop_loss_percent,
                MetadataKeys.TAKE_PROFIT_PERCENT: risk_inputs.take_profit_percent,
                MetadataKeys.RISK_PER_TRADE_PERCENT: risk_inputs.risk_per_trade_percent,
                MetadataKeys.ACCOUNT_BALANCE: risk_inputs.account_balance,
            },
        )
        try:
            return self._risk_service.execute(context)
        except Exception as exc:  # noqa: BLE001 - normalize any unexpected engine failure
            from Services.service_result import ServiceResult

            return ServiceResult.fail(
                error=exc,
                message=f"RiskManagementService raised an unexpected error: {exc}",
            )

    def _persist(
        self,
        *,
        symbol: str,
        generated_at: str,
        status: str,
        source_snapshot_id: Optional[int],
        reason: Optional[str],
        entry_price: Optional[float] = None,
        stop_loss_price: Optional[float] = None,
        take_profit_price: Optional[float] = None,
        risk_amount: Optional[float] = None,
        position_size: Optional[float] = None,
        risk_reward_ratio: Optional[float] = None,
    ) -> DecisionBrief:
        if status != STATUS_SUCCESS:
            # Only SUCCESS may carry a plan, whatever the caller passed.
            entry_price = None
            stop_loss_price = None
            take_profit_price = None
            risk_amount = None
            position_size = None
            risk_reward_ratio = None

        return self._brief_repository.create(
            symbol=symbol,
            generated_at=generated_at,
            status=status,
            source_snapshot_id=source_snapshot_id,
            reason=reason,
            entry_price=entry_price,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            risk_amount=risk_amount,
            position_size=position_size,
            risk_reward_ratio=risk_reward_ratio,
        )