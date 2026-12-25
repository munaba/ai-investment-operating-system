"""Table ``daily_performance``: the result of one account over a period.

No code writes new rows any more; the dashboard still reads the old ones.
``starting_equity`` and ``ending_equity`` are NULL when there was no portfolio snapshot
to read them from. ``number_of_signals`` never had a source, so it is NULL.
"""

from __future__ import annotations

from .migrations import Migration

DAILY_PERFORMANCE_MIGRATIONS = (
    Migration(
        version=9,
        name="create_daily_performance_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS daily_performance (
                daily_performance_id  INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id            TEXT NOT NULL REFERENCES accounts(account_id),
                start_timestamp       TEXT NOT NULL,
                end_timestamp         TEXT NOT NULL,
                starting_equity       REAL NULL,
                ending_equity         REAL NULL,
                realized_result       REAL NOT NULL,
                unrealized_result     REAL NOT NULL,
                fees                  REAL NOT NULL,
                tax                   REAL NOT NULL,
                net_result            REAL NOT NULL,
                drawdown              REAL NOT NULL,
                number_of_signals     INTEGER NULL,
                number_of_executions  INTEGER NOT NULL,
                timestamp             TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_daily_performance_account_id
            ON daily_performance (account_id, daily_performance_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_daily_performance_period
            ON daily_performance (start_timestamp, end_timestamp)
            """,
        ],
    ),
)
