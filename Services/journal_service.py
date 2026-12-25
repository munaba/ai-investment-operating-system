"""JournalService: the user's own TAKE, SKIP or WAIT decision on a stored brief.

A TAKE is checked against the user's risk limits. An accepted TAKE can later get
an outcome, entered by hand. The journal never creates an order or a position.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import List, Optional

from Business.decision_brief_policy import DEFAULT_STALE_AFTER
from Business.risk_ledger_policy import (
    STATUS_RISK_REJECTED,
    RiskLedgerGateResult,
    RiskLedgerPolicy,
    RiskLedgerStats,
)
from Database.models import JournalEntry
from Repository.persistence.decision_brief_repository import DecisionBriefRepository
from Repository.persistence.journal_repository import JournalRepository
from Repository.persistence.risk_limits_repository import RiskLimitsRepository

DECISION_TAKE = "TAKE"
DECISION_SKIP = "SKIP"
DECISION_WAIT = "WAIT"
VALID_DECISIONS = frozenset({DECISION_TAKE, DECISION_SKIP, DECISION_WAIT})

VALID_OUTCOME_STATUSES = frozenset({"OPEN", "CLOSED_WIN", "CLOSED_LOSS", "CLOSED_BREAKEVEN"})


class JournalService:
    """Records decisions and outcomes, and reads them back."""

    def __init__(
        self,
        brief_repository: DecisionBriefRepository,
        risk_limits_repository: RiskLimitsRepository,
        journal_repository: JournalRepository,
        risk_ledger_policy: RiskLedgerPolicy,
    ) -> None:
        self._brief_repository = brief_repository
        self._risk_limits_repository = risk_limits_repository
        self._journal_repository = journal_repository
        self._risk_ledger_policy = risk_ledger_policy

    def record_decision(
        self,
        brief_id: int,
        decision: str,
        *,
        note: Optional[str] = None,
    ) -> JournalEntry:
        """Store a decision (case-insensitive) on ``brief_id``.

        A TAKE that breaks a personal limit, or that uses an old brief, is stored as
        ``RISK_REJECTED`` and not raised.

        Raises:
            ValueError: If ``decision`` is unknown or the brief does not exist.
            RepositoryError: If the database fails.
        """
        decision = decision.upper()
        if decision not in VALID_DECISIONS:
            raise ValueError(f"decision must be one of {sorted(VALID_DECISIONS)}, got {decision!r}.")

        brief = self._brief_repository.get_by_id(brief_id)
        if brief is None:
            raise ValueError(f"No DecisionBrief exists with brief_id={brief_id}.")

        limits = self._risk_limits_repository.get_current()
        stats = self._compute_stats()
        gate = self._risk_ledger_policy.evaluate(decision, brief, limits, stats)

        now = datetime.now(timezone.utc)
        age = now - datetime.fromisoformat(brief.generated_at)
        if decision == DECISION_TAKE and age > DEFAULT_STALE_AFTER:
            gate = RiskLedgerGateResult(
                status=STATUS_RISK_REJECTED,
                reason=f"The brief is {age} old (stale after {DEFAULT_STALE_AFTER}); its prices are out of date. "
                       "Generate a new brief first.",
            )

        decided_at = now.isoformat()
        planned_r = brief.risk_reward_ratio if (decision == DECISION_TAKE and brief.status == "SUCCESS") else None

        return self._journal_repository.create(
            brief_id=brief.brief_id,
            symbol=brief.symbol,
            decision=decision,
            decided_at=decided_at,
            note=note,
            risk_policy_status=gate.status,
            risk_policy_reason=gate.reason,
            planned_r=planned_r,
            created_at=decided_at,
        )

    def record_outcome(
        self,
        entry_id: int,
        *,
        outcome_status: str,
        exit_price: Optional[float] = None,
        closed_at: Optional[str] = None,
    ) -> JournalEntry:
        """Attach an outcome to an accepted TAKE.

        ``realized_r`` stays None when there is no exit price, or when the brief has no
        entry and stop price with a positive risk per share.

        Args:
            outcome_status: OPEN, CLOSED_WIN, CLOSED_LOSS or CLOSED_BREAKEVEN
                (case-insensitive).
            exit_price: Required for every status except OPEN; the daily loss limit needs it.
            closed_at: ISO-8601 timestamp. Defaults to the current UTC time.

        Raises:
            ValueError: If the entry does not exist, is not an accepted TAKE or is already
                closed, or if the status or the exit price is not valid.
            RepositoryError: If the database fails.
        """
        entry = self._journal_repository.get_by_id(entry_id)
        if entry is None:
            raise ValueError(f"No journal entry exists with entry_id={entry_id}.")

        if entry.decision != DECISION_TAKE or entry.risk_policy_status != "ACCEPTED":
            raise ValueError(
                f"Journal entry {entry_id} is a {entry.decision}/{entry.risk_policy_status} decision -- "
                "only an ACCEPTED TAKE can record an outcome."
            )

        outcome_status = outcome_status.upper()
        if outcome_status not in VALID_OUTCOME_STATUSES:
            raise ValueError(f"outcome_status must be one of {sorted(VALID_OUTCOME_STATUSES)}, got {outcome_status!r}.")

        if entry.outcome_status and entry.outcome_status != "OPEN":
            raise ValueError(f"Journal entry {entry_id} is already {entry.outcome_status}; a closed entry is final.")
        if outcome_status != "OPEN" and exit_price is None:
            raise ValueError(f"{outcome_status} needs an exit price; without it the loss limits cannot count this trade.")
        if exit_price is not None and not (math.isfinite(exit_price) and exit_price > 0):
            raise ValueError(f"exit_price must be a positive number, got {exit_price!r}.")

        realized_r = self._calculate_realized_r(entry, exit_price)
        resolved_closed_at = closed_at or datetime.now(timezone.utc).isoformat()

        updated = self._journal_repository.record_outcome(
            entry_id,
            outcome_status=outcome_status,
            exit_price=exit_price,
            realized_r=realized_r,
            closed_at=resolved_closed_at,
        )
        assert updated is not None  # entry existed above, and entries are never deleted
        return updated

    def get_by_id(self, entry_id: int) -> Optional[JournalEntry]:
        return self._journal_repository.get_by_id(entry_id)

    def list_by_symbol(self, symbol: str) -> List[JournalEntry]:
        return self._journal_repository.list_by_symbol(symbol.upper())

    def list_all(self) -> List[JournalEntry]:
        return self._journal_repository.list_all()

    def _calculate_realized_r(self, entry: JournalEntry, exit_price: Optional[float]) -> Optional[float]:
        if exit_price is None:
            return None
        brief = self._brief_repository.get_by_id(entry.brief_id)
        if brief is None or brief.entry_price is None or brief.stop_loss_price is None:
            return None
        risk_per_unit = brief.entry_price - brief.stop_loss_price
        if risk_per_unit <= 0:
            return None
        return (exit_price - brief.entry_price) / risk_per_unit

    def _compute_stats(self) -> RiskLedgerStats:
        """Compute today's risk statistics from the stored entries.

        "Today" is the UTC day, so it starts at 07:00 WIB.
        """
        entries = self._journal_repository.list_all()
        today = datetime.now(timezone.utc).date().isoformat()

        trades_taken_today = sum(
            1
            for e in entries
            if e.decision == DECISION_TAKE and e.risk_policy_status == "ACCEPTED" and e.decided_at[:10] == today
        )

        closed_entries = [e for e in entries if e.outcome_status in ("CLOSED_WIN", "CLOSED_LOSS", "CLOSED_BREAKEVEN")]
        closed_entries.sort(key=lambda e: (e.closed_at or "", e.entry_id))

        realized_loss_today = 0.0
        for e in closed_entries:
            if e.outcome_status == "CLOSED_LOSS" and e.closed_at and e.closed_at[:10] == today and e.realized_r is not None:
                brief = self._brief_repository.get_by_id(e.brief_id)
                if brief is not None and brief.risk_amount is not None:
                    realized_loss_today += abs(e.realized_r) * brief.risk_amount

        current_loss_streak = 0
        for e in reversed(closed_entries):
            if e.outcome_status == "CLOSED_LOSS":
                current_loss_streak += 1
            else:
                break

        return RiskLedgerStats(
            trades_taken_today=trades_taken_today,
            realized_loss_today=realized_loss_today,
            current_loss_streak=current_loss_streak,
        )