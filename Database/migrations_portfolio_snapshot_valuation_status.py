"""Adds ``valuation_status`` to ``portfolio_snapshots``.

FRESH means all prices were current, STALE that at least one was an older price. NULL
means it was not recorded, which is the case for all new rows.
"""

from __future__ import annotations

from .migrations import Migration

PORTFOLIO_SNAPSHOT_VALUATION_STATUS_MIGRATIONS = (
    Migration(
        version=29,
        name="add_valuation_status_to_portfolio_snapshots",
        up_statements=[
            "ALTER TABLE portfolio_snapshots ADD COLUMN valuation_status TEXT NULL",
        ],
    ),
)
