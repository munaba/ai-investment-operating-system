from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from Database.models import OrderApproval
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class OrderApprovalRepository(BasePersistenceRepository):
    """Proof that the user approved an order, one row per executed order. ``PaperTradingEngine``
    checks the approval before the trade and writes this row after it."""

    def get_by_order_id(self, order_id: int) -> Optional[OrderApproval]:
        result = self._execute(
            "SELECT * FROM order_approvals WHERE order_id = ?",
            (order_id,),
        )
        return self._row_to_approval(result.rows[0]) if result.rows else None

    def create(
        self,
        order_id: int,
        trade_id: int,
        account_id: str,
        approved: bool,
    ) -> OrderApproval:
        """Raises ``RepositoryError`` when the order already has a row or one of the ids does not
        exist. The trade is already stored by then, so the caller must not undo it."""
        now = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            INSERT INTO order_approvals
                (order_id, trade_id, account_id, approved, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (order_id, trade_id, account_id, 1 if approved else 0, now),
        )
        return OrderApproval(
            order_id=order_id,
            trade_id=trade_id,
            account_id=account_id,
            approved=approved,
            recorded_at=now,
        )

    @staticmethod
    def _row_to_approval(row) -> OrderApproval:
        return OrderApproval(
            order_id=row["order_id"],
            trade_id=row["trade_id"],
            account_id=row["account_id"],
            approved=bool(row["approved"]),
            recorded_at=row["recorded_at"],
        )