"""Table ``decision_briefs``: every verdict of ``DecisionBriefService``.

Only a SUCCESS row has values in the plan columns (``entry_price`` to
``risk_reward_ratio``); the service enforces this, not the table.
``source_snapshot_id`` is NULL when the symbol had no scan result.
"""

from __future__ import annotations

from .migrations import Migration

DECISION_BRIEFS_MIGRATIONS = (
    Migration(
        version=19,
        name="create_decision_briefs_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS decision_briefs (
                brief_id            INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol              TEXT NOT NULL,
                generated_at        TEXT NOT NULL,
                status              TEXT NOT NULL,
                source_snapshot_id  INTEGER REFERENCES ranking_snapshots(snapshot_id),
                reason              TEXT,
                entry_price         REAL,
                stop_loss_price     REAL,
                take_profit_price   REAL,
                risk_amount         REAL,
                position_size       REAL,
                risk_reward_ratio   REAL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_decision_briefs_symbol_generated_at
            ON decision_briefs (symbol, generated_at)
            """,
        ],
    ),
)