"""Tables ``operator_feedback`` and ``final_review_records``.

A window can have many feedback rows but only one final review; the unique index
enforces that. ``concerns``, ``known_limitations`` and ``operator_feedback_ids`` hold JSON
lists. ``human_decision`` stays PENDING until the user decides.
"""

from __future__ import annotations

from .migrations import Migration

SUSTAINED_USE_FINAL_REVIEW_MIGRATIONS = (
    Migration(
        version=31,
        name="create_operator_feedback_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS operator_feedback (
                feedback_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                observation_window_id       INTEGER NOT NULL,
                recorded_at                 TEXT NOT NULL,
                operator_rating             INTEGER,
                alert_usefulness            TEXT,
                data_reliability_feedback   TEXT,
                decision_quality_feedback   TEXT,
                workflow_usability_feedback TEXT,
                free_text                   TEXT,
                concerns                    TEXT NOT NULL DEFAULT '[]',
                operator_label              TEXT
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_operator_feedback_window "
            "ON operator_feedback (observation_window_id)",
        ],
    ),
    Migration(
        version=32,
        name="create_final_review_records_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS final_review_records (
                review_id              INTEGER PRIMARY KEY AUTOINCREMENT,
                observation_window_id  INTEGER NOT NULL,
                reviewed_at            TEXT NOT NULL,
                evidence_status        TEXT NOT NULL,
                known_limitations      TEXT NOT NULL DEFAULT '[]',
                operator_feedback_ids  TEXT NOT NULL DEFAULT '[]',
                human_decision         TEXT NOT NULL DEFAULT 'PENDING',
                decision_note          TEXT,
                decided_at             TEXT,
                decided_by             TEXT,
                created_at             TEXT NOT NULL,
                updated_at             TEXT NOT NULL
            )
            """,
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_final_review_records_window "
            "ON final_review_records (observation_window_id)",
            "CREATE INDEX IF NOT EXISTS idx_final_review_records_decision "
            "ON final_review_records (human_decision)",
        ],
    ),
)