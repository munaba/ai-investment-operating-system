"""Table ``order_idempotency_keys``: request keys that already led to a trade.

``PaperTradingEngine`` writes the key in the same transaction as the trade and refuses a
second order with it.
"""

from __future__ import annotations

from .migrations import Migration

IDEMPOTENCY_MIGRATIONS = (
    Migration(
        version=12,
        name="create_order_idempotency_keys_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS order_idempotency_keys (
                idempotency_key TEXT PRIMARY KEY,
                account_id      TEXT NOT NULL REFERENCES accounts(account_id),
                order_id        INTEGER NOT NULL REFERENCES orders(order_id),
                trade_id        INTEGER NOT NULL REFERENCES trades(trade_id),
                created_at      TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_order_idempotency_keys_account_id
            ON order_idempotency_keys (account_id)
            """,
        ],
    ),
)
