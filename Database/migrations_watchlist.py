"""Table ``watchlist``: the symbols to scan, for a single user. ``added_at`` is UTC."""

from __future__ import annotations

from .migrations import Migration

WATCHLIST_MIGRATIONS = (
    Migration(
        version=1,
        name="create_watchlist_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                ticker      TEXT PRIMARY KEY,
                added_at    TEXT NOT NULL
            )
            """
        ],
    ),
)