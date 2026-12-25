from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from Database.models import OrderIdempotencyKey
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class OrderIdempotencyRepository(BasePersistenceRepository):
    """Idempotency keys of executed orders, so that a repeated request does not trade twice.
    ``PaperTradingEngine`` looks the key up first; the primary key stops a duplicate insert."""

    def transaction(self):
        """Group several repository calls into one all-or-nothing write (``PaperTradingEngine``
        wraps a whole fill in it).

        Exclusive: it takes the write lock at once and waits for a running tick. A plain transaction
        that reads first cannot wait for the lock and fails with "database is locked".
        """
        return self._session(exclusive=True)

    def get_by_key(self, idempotency_key: str) -> Optional[OrderIdempotencyKey]:
        """A row means that this key already produced a trade."""
        result = self._execute(
            "SELECT * FROM order_idempotency_keys WHERE idempotency_key = ?",
            (idempotency_key,),
        )
        return self._row_to_key(result.rows[0]) if result.rows else None

    def create(
        self,
        idempotency_key: str,
        account_id: str,
        order_id: int,
        trade_id: int,
    ) -> OrderIdempotencyKey:
        """Raises ``RepositoryError`` when the key exists or one of the ids does not."""
        now = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            INSERT INTO order_idempotency_keys
                (idempotency_key, account_id, order_id, trade_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (idempotency_key, account_id, order_id, trade_id, now),
        )
        return OrderIdempotencyKey(
            idempotency_key=idempotency_key,
            account_id=account_id,
            order_id=order_id,
            trade_id=trade_id,
            created_at=now,
        )

    @staticmethod
    def _row_to_key(row) -> OrderIdempotencyKey:
        return OrderIdempotencyKey(
            idempotency_key=row["idempotency_key"],
            account_id=row["account_id"],
            order_id=row["order_id"],
            trade_id=row["trade_id"],
            created_at=row["created_at"],
        )
