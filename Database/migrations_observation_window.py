"""Table ``operator_observation_windows``: periods the operator chose to review.

``start_at`` and ``end_at`` are local times in ``timezone``, stored as typed. The rule
that only one window is ACTIVE is in ``ObservationWindowService``, not in the table.
"""

from __future__ import annotations

from .migrations import Migration

OBSERVATION_WINDOW_MIGRATIONS = (
    Migration(
        version=30,
        name="create_operator_observation_windows_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS operator_observation_windows (
                window_id    INTEGER PRIMARY KEY AUTOINCREMENT,
                start_at     TEXT NOT NULL,
                end_at       TEXT NOT NULL,
                timezone     TEXT NOT NULL,
                note         TEXT,
                status       TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                closed_at    TEXT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_observation_windows_status "
            "ON operator_observation_windows (status)",
        ],
    ),
)
