"""Table ``valuation_observations``: the last known price per account and symbol.

``observed_at`` is when the price was seen, in UTC. No code uses this table any more.
"""

from __future__ import annotations

from .migrations import Migration

VALUATION_OBSERVATIONS_MIGRATIONS = (
    Migration(
        version=28,
        name="create_valuation_observations_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS valuation_observations (
                account_id   TEXT NOT NULL REFERENCES accounts(account_id),
                symbol       TEXT NOT NULL,
                price        REAL NOT NULL,
                observed_at  TEXT NOT NULL,
                source       TEXT NOT NULL,
                PRIMARY KEY (account_id, symbol)
            )
            """,
        ],
    ),
)
