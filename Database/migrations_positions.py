"""Table ``positions``: one row per holding, from first buy to full sale.

Account and symbol are not unique: a buy after a full sale makes a new row. The CHECK
lists come from ``position_constants``. Changing those values does not change a table
that already exists; that needs a new migration.
"""

from __future__ import annotations

from .migrations import Migration
from .position_constants import POSITION_DIRECTIONS, POSITION_STATUSES


def _sql_in_list(values: "tuple[str, ...]") -> str:
    """Return an SQL list: ``'open', 'closed'``. Only for constants: nothing is escaped."""
    return ", ".join(f"'{v}'" for v in values)


POSITIONS_MIGRATIONS = (
    Migration(
        version=3,
        name="create_positions_table",
        up_statements=[
            f"""
            CREATE TABLE IF NOT EXISTS positions (
                position_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id      TEXT NOT NULL REFERENCES accounts(account_id),
                symbol          TEXT NOT NULL,
                quantity        REAL NOT NULL,
                average_price   REAL NOT NULL,
                realized_pnl    REAL NOT NULL,
                status          TEXT NOT NULL CHECK (
                                    status IN ({_sql_in_list(POSITION_STATUSES)})
                                ),
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_positions_account_symbol_status
            ON positions (account_id, symbol, status)
            """,
        ],
    ),
    # Protective prices; NULL means not set. ``PositionManager`` checks that the stop is
    # below the average price and the target above it.
    Migration(
        version=14,
        name="add_positions_stop_loss_take_profit_columns",
        up_statements=[
            "ALTER TABLE positions ADD COLUMN stop_loss REAL NULL",
            "ALTER TABLE positions ADD COLUMN take_profit REAL NULL",
        ],
    ),
    # Buy fees of the shares still held. Rows from before this column get 0.0, so the
    # buy fees of those positions are missing.
    Migration(
        version=17,
        name="add_positions_buy_fee_accumulated_column",
        up_statements=[
            "ALTER TABLE positions ADD COLUMN buy_fee_accumulated REAL NOT NULL DEFAULT 0.0",
        ],
    ),
    # Every position is LONG, also the rows from before this column. ``quantity`` is
    # never negative.
    Migration(
        version=18,
        name="add_positions_direction_column",
        up_statements=[
            "ALTER TABLE positions ADD COLUMN direction TEXT NOT NULL DEFAULT 'LONG' "
            f"CHECK (direction IN ({_sql_in_list(POSITION_DIRECTIONS)}))",
        ],
    ),
)