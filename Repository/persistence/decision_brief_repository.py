from __future__ import annotations

from typing import List, Optional

from Database.models import DecisionBrief
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class DecisionBriefRepository(BasePersistenceRepository):
    """Decision briefs. A row never changes; a correction is a new row."""

    def create(
        self,
        symbol: str,
        generated_at: str,
        status: str,
        *,
        source_snapshot_id: Optional[int] = None,
        reason: Optional[str] = None,
        entry_price: Optional[float] = None,
        stop_loss_price: Optional[float] = None,
        take_profit_price: Optional[float] = None,
        risk_amount: Optional[float] = None,
        position_size: Optional[float] = None,
        risk_reward_ratio: Optional[float] = None,
    ) -> DecisionBrief:
        """Store one brief. Nothing is checked here.

        Args:
            generated_at: ISO-8601 time.
            status: One of ``ALL_STATUSES`` in ``Services.decision_brief_service``.
            reason: Explains every status except ``SUCCESS``.
            entry_price: Like the other plan values, ``None`` unless the status is ``SUCCESS``.
        """
        result = self._execute(
            """
            INSERT INTO decision_briefs
                (symbol, generated_at, status, source_snapshot_id, reason,
                 entry_price, stop_loss_price, take_profit_price,
                 risk_amount, position_size, risk_reward_ratio)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                symbol,
                generated_at,
                status,
                source_snapshot_id,
                reason,
                entry_price,
                stop_loss_price,
                take_profit_price,
                risk_amount,
                position_size,
                risk_reward_ratio,
            ),
        )
        return DecisionBrief(
            brief_id=result.lastrowid,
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

    def get_by_id(self, brief_id: int) -> Optional[DecisionBrief]:
        result = self._execute(
            "SELECT * FROM decision_briefs WHERE brief_id = ?",
            (brief_id,),
        )
        return self._row_to_brief(result.rows[0]) if result.rows else None

    def get_latest_for_symbol(self, symbol: str) -> Optional[DecisionBrief]:
        """Newest by ``generated_at``. With equal times the row that was stored last wins."""
        result = self._execute(
            """
            SELECT * FROM decision_briefs
            WHERE symbol = ?
            ORDER BY generated_at DESC, brief_id DESC
            LIMIT 1
            """,
            (symbol,),
        )
        return self._row_to_brief(result.rows[0]) if result.rows else None

    def list_by_symbol(self, symbol: str) -> List[DecisionBrief]:
        result = self._execute(
            "SELECT * FROM decision_briefs WHERE symbol = ? ORDER BY brief_id ASC",
            (symbol,),
        )
        return [self._row_to_brief(row) for row in result.rows]

    def list_all(self) -> List[DecisionBrief]:
        result = self._execute("SELECT * FROM decision_briefs ORDER BY brief_id ASC")
        return [self._row_to_brief(row) for row in result.rows]

    @staticmethod
    def _row_to_brief(row) -> DecisionBrief:
        return DecisionBrief(
            brief_id=row["brief_id"],
            symbol=row["symbol"],
            generated_at=row["generated_at"],
            status=row["status"],
            source_snapshot_id=row["source_snapshot_id"],
            reason=row["reason"],
            entry_price=row["entry_price"],
            stop_loss_price=row["stop_loss_price"],
            take_profit_price=row["take_profit_price"],
            risk_amount=row["risk_amount"],
            position_size=row["position_size"],
            risk_reward_ratio=row["risk_reward_ratio"],
        )