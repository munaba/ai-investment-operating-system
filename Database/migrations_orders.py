"""Table ``orders``.

The CHECK list of ``status`` comes from ``order_constants``. Changing it does not change
a table that already exists; that needs a new migration. ``filled_price`` and
``filled_quantity`` are 0 until the order is filled.
"""

from __future__ import annotations

from .migrations import Migration
from .order_constants import ORDER_STATUSES


def _sql_in_list(values: "tuple[str, ...]") -> str:
    """Return an SQL list: ``'NEW', 'VALIDATED'``. Only for constants: nothing is escaped."""
    return ", ".join(f"'{v}'" for v in values)


ORDERS_MIGRATIONS = (
    Migration(
        version=4,
        name="create_orders_table",
        up_statements=[
            f"""
            CREATE TABLE IF NOT EXISTS orders (
                order_id            INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id          TEXT NOT NULL REFERENCES accounts(account_id),
                symbol              TEXT NOT NULL,
                action              TEXT NOT NULL,
                quantity            REAL NOT NULL,
                requested_price     REAL NOT NULL,
                filled_price        REAL NOT NULL,
                filled_quantity     REAL NOT NULL DEFAULT 0,
                status              TEXT NOT NULL CHECK (
                                        status IN ({_sql_in_list(ORDER_STATUSES)})
                                    ),
                reason              TEXT NOT NULL,
                created_at          TEXT NOT NULL,
                updated_at          TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_orders_account_status
            ON orders (account_id, status)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_orders_account_created_at
            ON orders (account_id, created_at)
            """,
        ],
    ),
    # ``filled_at`` is the execution time of the trade. NULL means not filled, or an
    # order from before this column existed.
    Migration(
        version=13,
        name="add_orders_filled_at_column",
        up_statements=[
            "ALTER TABLE orders ADD COLUMN filled_at TEXT NULL",
        ],
    ),
    # ``analysis_snapshot_id`` is the ``RankingSnapshot`` behind the order, NULL without
    # one. There is no foreign key, because the two tables come from separate migrations.
    Migration(
        version=15,
        name="add_orders_analysis_snapshot_id_column",
        up_statements=[
            "ALTER TABLE orders ADD COLUMN analysis_snapshot_id INTEGER NULL",
        ],
    ),
)