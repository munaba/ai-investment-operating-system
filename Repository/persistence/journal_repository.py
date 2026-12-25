from __future__ import annotations

from typing import List, Optional

from Database.models import JournalEntry
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class JournalRepository(BasePersistenceRepository):
    """Decision journal: what the person decided about a brief and, later, how it ended. ``create``
    stores the decision for good; ``record_outcome`` only fills the outcome columns."""

    def create(
        self,
        *,
        brief_id: int,
        symbol: str,
        decision: str,
        decided_at: str,
        risk_policy_status: str,
        created_at: str,
        note: Optional[str] = None,
        risk_policy_reason: Optional[str] = None,
        planned_r: Optional[float] = None,
    ) -> JournalEntry:
        """Store a decision. The outcome columns stay empty.

        Args:
            decision: ``TAKE``, ``SKIP`` or ``WAIT``.
            risk_policy_status: ``ACCEPTED`` or ``RISK_REJECTED``, from ``RiskLedgerPolicy``.
            planned_r: The ``risk_reward_ratio`` of the brief, if it has one.
        """
        result = self._execute(
            """
            INSERT INTO journal_entries
                (brief_id, symbol, decision, decided_at, note,
                 risk_policy_status, risk_policy_reason, planned_r, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                brief_id,
                symbol,
                decision,
                decided_at,
                note,
                risk_policy_status,
                risk_policy_reason,
                planned_r,
                created_at,
            ),
        )
        return JournalEntry(
            entry_id=result.lastrowid,
            brief_id=brief_id,
            symbol=symbol,
            decision=decision,
            decided_at=decided_at,
            risk_policy_status=risk_policy_status,
            created_at=created_at,
            note=note,
            risk_policy_reason=risk_policy_reason,
            planned_r=planned_r,
        )

    def record_outcome(
        self,
        entry_id: int,
        *,
        outcome_status: str,
        closed_at: str,
        exit_price: Optional[float] = None,
        realized_r: Optional[float] = None,
    ) -> Optional[JournalEntry]:
        """Returns ``None`` when the entry does not exist. A second call overwrites the first.

        Args:
            outcome_status: ``OPEN``, ``CLOSED_WIN``, ``CLOSED_LOSS`` or ``CLOSED_BREAKEVEN``.
            realized_r: Result as a multiple of the planned risk, ``None`` when it is not known.
        """
        if self.get_by_id(entry_id) is None:
            return None

        self._execute(
            """
            UPDATE journal_entries
            SET outcome_status = ?,
                exit_price = ?,
                realized_r = ?,
                closed_at = ?
            WHERE entry_id = ?
            """,
            (outcome_status, exit_price, realized_r, closed_at, entry_id),
        )
        return self.get_by_id(entry_id)

    def get_by_id(self, entry_id: int) -> Optional[JournalEntry]:
        result = self._execute(
            "SELECT * FROM journal_entries WHERE entry_id = ?",
            (entry_id,),
        )
        return self._row_to_entry(result.rows[0]) if result.rows else None

    def list_by_symbol(self, symbol: str) -> List[JournalEntry]:
        result = self._execute(
            "SELECT * FROM journal_entries WHERE symbol = ? ORDER BY entry_id ASC",
            (symbol,),
        )
        return [self._row_to_entry(row) for row in result.rows]

    def list_by_brief_id(self, brief_id: int) -> List[JournalEntry]:
        result = self._execute(
            "SELECT * FROM journal_entries WHERE brief_id = ? ORDER BY entry_id ASC",
            (brief_id,),
        )
        return [self._row_to_entry(row) for row in result.rows]

    def list_all(self) -> List[JournalEntry]:
        result = self._execute("SELECT * FROM journal_entries ORDER BY entry_id ASC")
        return [self._row_to_entry(row) for row in result.rows]

    @staticmethod
    def _row_to_entry(row) -> JournalEntry:
        return JournalEntry(
            entry_id=row["entry_id"],
            brief_id=row["brief_id"],
            symbol=row["symbol"],
            decision=row["decision"],
            decided_at=row["decided_at"],
            risk_policy_status=row["risk_policy_status"],
            created_at=row["created_at"],
            note=row["note"],
            risk_policy_reason=row["risk_policy_reason"],
            planned_r=row["planned_r"],
            outcome_status=row["outcome_status"],
            exit_price=row["exit_price"],
            realized_r=row["realized_r"],
            closed_at=row["closed_at"],
        )