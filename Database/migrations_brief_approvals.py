"""Table ``brief_approvals``: which approved brief led to which paper order and trade.

``brief_id`` is the primary key, so a brief can lead to one order at most.
``approved_at`` is the time of the user's decision, ``recorded_at`` the time of the row.
No code writes new rows any more.
"""

from __future__ import annotations

from .migrations import Migration

BRIEF_APPROVALS_MIGRATIONS = (
    Migration(
        version=27,
        name="create_brief_approvals_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS brief_approvals (
                brief_id     INTEGER PRIMARY KEY REFERENCES decision_briefs(brief_id),
                order_id     INTEGER NOT NULL REFERENCES orders(order_id),
                trade_id     INTEGER NOT NULL REFERENCES trades(trade_id),
                approved_at  TEXT NOT NULL,
                recorded_at  TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_brief_approvals_order_id
            ON brief_approvals (order_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_brief_approvals_trade_id
            ON brief_approvals (trade_id)
            """,
        ],
    ),
)