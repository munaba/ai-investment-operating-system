"""PortfolioSnapshotService: stores the value of an account at one moment, and reads the equity
curve back.

``equity`` is ``cash + market_value``. ``Account.equity`` is not used because nothing computes
it. ``exposure`` is always ``None``: there is no source for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

from Business.maximum_drawdown_engine import MaximumDrawdownEngine
from Business.unrealized_pnl_engine import UnrealizedPnLEngine
from Core.exceptions import ValidationError
from Database.models import PortfolioSnapshot
from Database.position_constants import POSITION_STATUSES
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.portfolio_snapshot_repository import PortfolioSnapshotRepository
from Repository.persistence.position_repository import PositionRepository

_OPEN_STATUS = "open"
assert _OPEN_STATUS in POSITION_STATUSES  # stop at import if the status name changes


@dataclass
class EquityCurvePoint:
    """Account value at one stored snapshot. Gaps between snapshots are not filled."""

    timestamp: str
    equity: float


class PortfolioSnapshotService:
    """Reads accounts and positions, writes only ``PortfolioSnapshot`` rows."""

    def __init__(
        self,
        account_repository: AccountRepository,
        position_repository: PositionRepository,
        unrealized_pnl_engine: UnrealizedPnLEngine,
        maximum_drawdown_engine: MaximumDrawdownEngine,
        portfolio_snapshot_repository: PortfolioSnapshotRepository,
    ) -> None:
        self._account_repository = account_repository
        self._position_repository = position_repository
        self._unrealized_pnl_engine = unrealized_pnl_engine
        self._maximum_drawdown_engine = maximum_drawdown_engine
        self._portfolio_snapshot_repository = portfolio_snapshot_repository

    def take_snapshot(self, account_id: str) -> PortfolioSnapshot:
        """Value the account now, store the snapshot and return it.

        ``realized_pnl`` sums open and closed positions. ``drawdown`` is the largest one over all
        stored snapshots plus this one.

        Raises:
            ValidationError: unknown account, or no market price for one open position. Then
                nothing is stored: a missing price is never guessed.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot take portfolio snapshot: account {account_id} not found",
                details={"account_id": account_id},
            )

        all_positions = self._position_repository.list_by_account(account_id)
        open_positions = [p for p in all_positions if p.status == _OPEN_STATUS]

        market_value = 0.0
        unrealized_pnl = 0.0
        for position in open_positions:
            result = self._unrealized_pnl_engine.calculate(position)
            market_value += result.market_price * position.quantity
            unrealized_pnl += result.unrealized_pnl

        realized_pnl = sum(p.realized_pnl for p in all_positions)

        cash = account.cash
        equity = cash + market_value

        prior_snapshots = self._portfolio_snapshot_repository.list_by_account(account_id)
        equity_curve: List[float] = [s.equity for s in prior_snapshots] + [equity]
        drawdown_result = self._maximum_drawdown_engine.calculate(equity_curve)

        timestamp = datetime.now(timezone.utc).isoformat()

        return self._portfolio_snapshot_repository.create(
            account_id=account_id,
            cash=cash,
            market_value=market_value,
            equity=equity,
            realized_pnl=realized_pnl,
            unrealized_pnl=unrealized_pnl,
            drawdown=drawdown_result.maximum_drawdown,
            timestamp=timestamp,
            exposure=None,
        )

    def get_equity_curve(
        self,
        account_id: str,
        *,
        start_timestamp: Optional[str] = None,
        end_timestamp: Optional[str] = None,
    ) -> List[EquityCurvePoint]:
        """The stored account values, oldest first, ``[]`` without snapshots.

        Args:
            start_timestamp: inclusive ISO-8601 bound.
            end_timestamp: inclusive ISO-8601 bound.

        Raises:
            ValidationError: unknown account.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build equity curve: account {account_id} not found",
                details={"account_id": account_id},
            )

        snapshots = self._portfolio_snapshot_repository.list_by_account_for_equity_curve(
            account_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
        )
        return [
            EquityCurvePoint(timestamp=s.timestamp, equity=s.equity)
            for s in snapshots
        ]