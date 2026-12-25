from __future__ import annotations

from typing import List, Optional

from Database.models import Trade
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class TradeRepository(BasePersistenceRepository):
    """Executed trades, with the price, fee and tax from ``ExecutionService``. A row never changes;
    a correction is a new row. The table allows several trades per order (partial fills)."""

    def create(
        self,
        order_id: int,
        account_id: str,
        symbol: str,
        action: str,
        quantity: float,
        fill_price: float,
        fee: float,
        tax: float,
        executed_at: str,
    ) -> Trade:
        """``executed_at`` is the ISO-8601 time of the trade, not of the insert. ``action`` is not
        checked. Raises ``RepositoryError`` when the order or the account does not exist."""
        result = self._execute(
            """
            INSERT INTO trades
                (order_id, account_id, symbol, action, quantity,
                 fill_price, fee, tax, executed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id, account_id, symbol, action, quantity,
                fill_price, fee, tax, executed_at,
            ),
        )
        return Trade(
            trade_id=result.lastrowid,
            order_id=order_id,
            account_id=account_id,
            symbol=symbol,
            action=action,
            quantity=quantity,
            fill_price=fill_price,
            fee=fee,
            tax=tax,
            executed_at=executed_at,
        )

    def get_by_id(self, trade_id: int) -> Optional[Trade]:
        result = self._execute("SELECT * FROM trades WHERE trade_id = ?", (trade_id,))
        return self._row_to_trade(result.rows[0]) if result.rows else None

    def list_by_account(self, account_id: str) -> List[Trade]:
        result = self._execute(
            "SELECT * FROM trades WHERE account_id = ? ORDER BY trade_id ASC",
            (account_id,),
        )
        return [self._row_to_trade(row) for row in result.rows]

    def list_by_order(self, order_id: int) -> List[Trade]:
        result = self._execute(
            "SELECT * FROM trades WHERE order_id = ? ORDER BY trade_id ASC",
            (order_id,),
        )
        return [self._row_to_trade(row) for row in result.rows]

    def list_all(self) -> List[Trade]:
        result = self._execute("SELECT * FROM trades ORDER BY trade_id ASC")
        return [self._row_to_trade(row) for row in result.rows]

    @staticmethod
    def _row_to_trade(row) -> Trade:
        return Trade(
            trade_id=row["trade_id"],
            order_id=row["order_id"],
            account_id=row["account_id"],
            symbol=row["symbol"],
            action=row["action"],
            quantity=row["quantity"],
            fill_price=row["fill_price"],
            fee=row["fee"],
            tax=row["tax"],
            executed_at=row["executed_at"],
        )