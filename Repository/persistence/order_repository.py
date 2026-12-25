from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from Core.exceptions import ValidationError
from Database.models import Order
from Database.order_constants import ORDER_STATUSES
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class OrderRepository(BasePersistenceRepository):
    """Buy and sell orders. ``OrderLifecycleService`` and ``ExecutionService`` decide the values and
    the order of the statuses; this class only checks that ``status`` is in ``ORDER_STATUSES``.
    ``action`` is not checked."""

    def create(
        self,
        account_id: str,
        symbol: str,
        action: str,
        quantity: float,
        requested_price: float,
        filled_price: float,
        status: str,
        reason: str,
        filled_quantity: float = 0.0,
        analysis_snapshot_id: Optional[int] = None,
    ) -> Order:
        """``analysis_snapshot_id`` is the ``RankingSnapshot`` behind the decision, if there is one;
        nothing checks that it exists.

        Raises ``ValidationError`` for an unknown status and ``RepositoryError`` for an unknown
        account.
        """
        self._validate_status(status)

        now = datetime.now(timezone.utc).isoformat()
        result = self._execute(
            """
            INSERT INTO orders
                (account_id, symbol, action, quantity, requested_price,
                 filled_price, filled_quantity, status, reason,
                 created_at, updated_at, filled_at, analysis_snapshot_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id, symbol, action, quantity, requested_price,
                filled_price, filled_quantity, status, reason, now, now, None,
                analysis_snapshot_id,
            ),
        )
        return Order(
            order_id=result.lastrowid,
            account_id=account_id,
            symbol=symbol,
            action=action,
            quantity=quantity,
            requested_price=requested_price,
            filled_price=filled_price,
            filled_quantity=filled_quantity,
            status=status,
            reason=reason,
            created_at=now,
            updated_at=now,
            filled_at=None,
            analysis_snapshot_id=analysis_snapshot_id,
        )

    def get_by_id(self, order_id: int) -> Optional[Order]:
        result = self._execute("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        return self._row_to_order(result.rows[0]) if result.rows else None

    def list_by_account(self, account_id: str) -> List[Order]:
        result = self._execute(
            "SELECT * FROM orders WHERE account_id = ? ORDER BY order_id ASC",
            (account_id,),
        )
        return [self._row_to_order(row) for row in result.rows]

    def list_all(self) -> List[Order]:
        result = self._execute("SELECT * FROM orders ORDER BY order_id ASC")
        return [self._row_to_order(row) for row in result.rows]

    def update(
        self,
        order_id: int,
        filled_price: float,
        filled_quantity: float,
        status: str,
        reason: str,
    ) -> None:
        """Overwrite the fill, status and reason. An unknown id is ignored without an error."""
        self._validate_status(status)

        updated_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            UPDATE orders
            SET filled_price = ?, filled_quantity = ?, status = ?, reason = ?, updated_at = ?
            WHERE order_id = ?
            """,
            (filled_price, filled_quantity, status, reason, updated_at, order_id),
        )

    def update_status(self, order_id: int, status: str, reason: str) -> None:
        """Like ``update``, but keeps the fill values."""
        self._validate_status(status)

        updated_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            UPDATE orders
            SET status = ?, reason = ?, updated_at = ?
            WHERE order_id = ?
            """,
            (status, reason, updated_at, order_id),
        )

    def record_fill(
        self,
        order_id: int,
        status: str,
        filled_price: float,
        filled_quantity: float,
        filled_at: str,
        reason: str,
    ) -> None:
        """Copy the fill from the stored ``Trade``, so that order and trade agree. The only method
        that writes ``filled_at``."""
        self._validate_status(status)

        updated_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            UPDATE orders
            SET status = ?, filled_price = ?, filled_quantity = ?,
                filled_at = ?, reason = ?, updated_at = ?
            WHERE order_id = ?
            """,
            (status, filled_price, filled_quantity, filled_at, reason, updated_at, order_id),
        )

    @staticmethod
    def _validate_status(status: str) -> None:
        if status not in ORDER_STATUSES:
            raise ValidationError(
                f"Invalid status '{status}': must be one of {list(ORDER_STATUSES)}",
                details={"status": status},
            )

    @staticmethod
    def _row_to_order(row) -> Order:
        # The column does not exist before migration 13.
        filled_at = row["filled_at"] if "filled_at" in row.keys() else None
        # The column does not exist before migration 15.
        analysis_snapshot_id = (
            row["analysis_snapshot_id"] if "analysis_snapshot_id" in row.keys() else None
        )
        return Order(
            order_id=row["order_id"],
            account_id=row["account_id"],
            symbol=row["symbol"],
            action=row["action"],
            quantity=row["quantity"],
            requested_price=row["requested_price"],
            filled_price=row["filled_price"],
            filled_quantity=row["filled_quantity"],
            status=row["status"],
            reason=row["reason"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            filled_at=filled_at,
            analysis_snapshot_id=analysis_snapshot_id,
        )