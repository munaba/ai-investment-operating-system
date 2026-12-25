"""Tables ``telegram_command_audit`` and ``telegram_inbound_state``.

The first is a log of received commands: rows are only added. The second stores the last
Telegram ``update_id`` that was read, so a restart does not handle a message twice.
"""

from __future__ import annotations

from .migrations import Migration

TELEGRAM_CONTROL_MIGRATIONS = (
    Migration(
        version=25,
        name="create_telegram_command_audit_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS telegram_command_audit (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                update_id     INTEGER,
                chat_id       TEXT,
                command       TEXT NOT NULL,
                raw_text      TEXT,
                status        TEXT NOT NULL,
                detail        TEXT,
                received_at   TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_telegram_command_audit_received_at "
            "ON telegram_command_audit (received_at)",
        ],
    ),
    Migration(
        version=26,
        name="create_telegram_inbound_state_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS telegram_inbound_state (
                state_key       TEXT PRIMARY KEY,
                last_update_id  INTEGER,
                updated_at      TEXT NOT NULL
            )
            """,
        ],
    ),
)