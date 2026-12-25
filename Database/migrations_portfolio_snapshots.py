"""Table ``portfolio_snapshots``: the state of an account at one moment.

``equity`` is ``cash + market_value``. ``drawdown`` is a fraction (0.1 is 10%).
``exposure`` never had a source, so it is NULL.
"""

from __future__ import annotations

from .migrations import Migration

PORTFOLIO_SNAPSHOTS_MIGRATIONS = (
    Migration(
        version=8,
        name="create_portfolio_snapshots_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS portfolio_snapshots (
                snapshot_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id      TEXT NOT NULL REFERENCES accounts(account_id),
                cash            REAL NOT NULL,
                market_value    REAL NOT NULL,
                equity          REAL NOT NULL,
                realized_pnl    REAL NOT NULL,
                unrealized_pnl  REAL NOT NULL,
                exposure        REAL NULL,
                drawdown        REAL NOT NULL,
                timestamp       TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_portfolio_snapshots_account_snapshot
            ON portfolio_snapshots (account_id, snapshot_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_portfolio_snapshots_timestamp
            ON portfolio_snapshots (timestamp)
            """,
        ],
    ),
)