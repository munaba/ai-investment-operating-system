"""Table ``trades``: one row per executed order. Rows are never changed.

``executed_at`` has no default: the caller supplies the time of the trade. ``fee`` and
``tax`` are amounts for the whole trade.
"""

from __future__ import annotations

from .migrations import Migration

TRADES_MIGRATIONS = (
    Migration(
        version=5,
        name="create_trades_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS trades (
                trade_id             INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id             INTEGER NOT NULL REFERENCES orders(order_id),
                account_id           TEXT NOT NULL REFERENCES accounts(account_id),
                symbol               TEXT NOT NULL,
                action               TEXT NOT NULL,
                quantity             REAL NOT NULL,
                fill_price           REAL NOT NULL,
                fee                  REAL NOT NULL,
                tax                  REAL NOT NULL,
                executed_at          TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_trades_account_id
            ON trades (account_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_trades_order_id
            ON trades (order_id)
            """,
        ],
    ),
)