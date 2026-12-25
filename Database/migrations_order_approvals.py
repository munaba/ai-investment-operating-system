"""Table ``order_approvals``: the user approval behind each order.

``order_id`` is the primary key, because an order is approved once. The row is written
after the trade is stored, and ``recorded_at`` is the time of the row, not of the
approval. There is no user column: this program has one user and no login.
"""

from __future__ import annotations

from .migrations import Migration

ORDER_APPROVALS_MIGRATIONS = (
    Migration(
        version=16,
        name="create_order_approvals_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS order_approvals (
                order_id     INTEGER PRIMARY KEY REFERENCES orders(order_id),
                trade_id     INTEGER NOT NULL REFERENCES trades(trade_id),
                account_id   TEXT NOT NULL REFERENCES accounts(account_id),
                approved     INTEGER NOT NULL,
                recorded_at  TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_order_approvals_account_id
            ON order_approvals (account_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_order_approvals_trade_id
            ON order_approvals (trade_id)
            """,
        ],
    ),
)