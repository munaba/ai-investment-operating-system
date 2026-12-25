"""Tables ``v2_rankings`` and ``v2_outcomes``: one row per market, signal date and stock.

``v2_rankings`` keeps the whole ranking of a day, also the stocks that were not picked.
``v2_outcomes`` keeps the prices of a finished rebalance. Without it each evaluation
asked Yahoo again, and a stock that Yahoo had dropped changed a final result.
"""
from __future__ import annotations

from .migrations import Migration

V2_RANKINGS_MIGRATIONS = (
    Migration(
        version=35,
        name="create_v2_rankings_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS v2_rankings (
                market         TEXT NOT NULL,
                signal_date    TEXT NOT NULL,
                symbol         TEXT NOT NULL,
                rank           INTEGER NOT NULL,
                score          REAL NOT NULL,
                is_rebalance   INTEGER NOT NULL,
                picked         INTEGER NOT NULL,
                model_version  TEXT NOT NULL,
                weights_json   TEXT,
                created_at     TEXT NOT NULL,
                PRIMARY KEY (market, signal_date, symbol)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_v2_rankings_rebalance
                ON v2_rankings (market, is_rebalance, signal_date)
            """,
        ],
    ),
    # last_close: last known close up to the exit date. tradable: 0 when the stock had no
    # volume in the 20 sessions up to the signal date.
    Migration(
        version=36,
        name="create_v2_outcomes_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS v2_outcomes (
                market       TEXT NOT NULL,
                signal_date  TEXT NOT NULL,
                symbol       TEXT NOT NULL,
                entry_date   TEXT NOT NULL,
                exit_date    TEXT NOT NULL,
                entry_close  REAL,
                exit_close   REAL,
                last_close   REAL,
                tradable     INTEGER NOT NULL,
                recorded_at  TEXT NOT NULL,
                PRIMARY KEY (market, signal_date, symbol)
            )
            """,
        ],
    ),
)
