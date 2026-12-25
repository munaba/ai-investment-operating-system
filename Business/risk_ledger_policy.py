"""RiskLedgerPolicy: may a person take the trade of a brief, given their own limits and recent
results?

It only compares. Stop, target and position size were already set when the brief was made.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from Database.models import DecisionBrief, RiskLimits

STATUS_ACCEPTED = "ACCEPTED"
STATUS_RISK_REJECTED = "RISK_REJECTED"


@dataclass(frozen=True)
class RiskLedgerStats:
    """Recent results from the journal.

    ``trades_taken_today`` counts accepted TAKE decisions. ``realized_loss_today`` is a positive
    amount in the currency of ``RiskLimits.reference_capital``. ``current_loss_streak`` counts
    the latest closed trades in a row that lost.
    """

    trades_taken_today: int
    realized_loss_today: float
    current_loss_streak: int


@dataclass(frozen=True)
class RiskLedgerGateResult:
    """``reason`` is ``None`` when ``status`` is ``ACCEPTED``."""

    status: str
    reason: Optional[str]


class RiskLedgerPolicy:
    """Checks the limits one by one. The first one that is broken gives the reason."""

    def evaluate(
        self,
        decision: str,
        brief: DecisionBrief,
        limits: Optional[RiskLimits],
        stats: RiskLedgerStats,
    ) -> RiskLedgerGateResult:
        """Decide whether ``decision`` (TAKE, SKIP or WAIT) can be accepted.

        SKIP and WAIT always pass because they use no capital. A TAKE needs saved limits, so
        ``limits=None`` rejects it, and a brief with status SUCCESS and a risk amount.
        """
        if decision != "TAKE":
            return RiskLedgerGateResult(status=STATUS_ACCEPTED, reason=None)

        if limits is None:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    "No personal risk limits are configured yet. Set them with "
                    "'python main.py risk-limits set ...' before recording a TAKE."
                ),
            )

        if limits.allowed_symbols and brief.symbol.upper() not in limits.allowed_symbols:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=f"Symbol '{brief.symbol}' is not in the allowed symbol list {limits.allowed_symbols}.",
            )

        if brief.status != "SUCCESS" or brief.risk_amount is None or brief.entry_price is None or brief.stop_loss_price is None:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    f"Linked brief (brief_id={brief.brief_id}, status={brief.status}) has no valid "
                    "priced plan to TAKE -- a brief must be SUCCESS with a real risk amount."
                ),
            )

        if brief.risk_amount <= 0:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=f"Linked brief's risk amount ({brief.risk_amount}) is not positive.",
            )

        max_risk_dollars = limits.reference_capital * (limits.max_risk_per_trade_percent / 100)
        if brief.risk_amount > max_risk_dollars:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    f"Planned risk {brief.risk_amount:.2f} exceeds max risk per trade "
                    f"{max_risk_dollars:.2f} ({limits.max_risk_per_trade_percent}% of reference "
                    f"capital {limits.reference_capital:.2f})."
                ),
            )

        if stats.realized_loss_today >= limits.max_daily_loss:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    f"Max daily loss reached: realized loss today "
                    f"{stats.realized_loss_today:.2f} >= limit {limits.max_daily_loss:.2f}."
                ),
            )

        if stats.trades_taken_today >= limits.max_trades_per_day:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    f"Max decisions/trades per day reached: {stats.trades_taken_today} "
                    f">= limit {limits.max_trades_per_day}."
                ),
            )

        if limits.loss_streak_cooldown > 0 and stats.current_loss_streak >= limits.loss_streak_cooldown:
            return RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=(
                    f"Loss-streak cooldown active: {stats.current_loss_streak} consecutive "
                    f"losses >= cooldown threshold {limits.loss_streak_cooldown}."
                ),
            )

        return RiskLedgerGateResult(status=STATUS_ACCEPTED, reason=None)