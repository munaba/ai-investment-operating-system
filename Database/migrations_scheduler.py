"""Tables ``scheduler_job_runs``, ``notification_dedup_state`` and ``audit_events``.

``scheduler_job_runs`` has one row per job and IDX trading date, with the latest attempt.
No code writes new rows to it any more.
``notification_dedup_state`` has one row per kind of alert, so a restart does not repeat
an alert. ``audit_events`` is a log: rows are only added.
"""

from __future__ import annotations

from .migrations import Migration

SCHEDULER_MIGRATIONS = (
    Migration(
        version=22,
        name="create_scheduler_job_runs_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS scheduler_job_runs (
                job_type       TEXT NOT NULL,
                trading_date   TEXT NOT NULL,
                status         TEXT NOT NULL,
                attempt        INTEGER NOT NULL DEFAULT 1,
                started_at     TEXT NOT NULL,
                finished_at    TEXT,
                next_retry_at  TEXT,
                detail         TEXT,
                PRIMARY KEY (job_type, trading_date)
            )
            """,
        ],
    ),
    Migration(
        version=23,
        name="create_notification_dedup_state_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS notification_dedup_state (
                alert_type      TEXT PRIMARY KEY,
                last_signature  TEXT,
                last_sent_at    TEXT,
                last_status     TEXT,
                updated_at      TEXT NOT NULL
            )
            """,
        ],
    ),
    Migration(
        version=24,
        name="create_audit_events_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type  TEXT NOT NULL,
                payload     TEXT,
                created_at  TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_audit_events_created_at "
            "ON audit_events (created_at)",
        ],
    ),
)