"""Table ``accounts``: one row per account.

``account_id`` is text chosen by the caller, so it survives an export or a restore.
The CHECK lists come from ``account_constants``. Changing those values does not change
a table that already exists; that needs a new migration.
"""

from __future__ import annotations

from .account_constants import ACCOUNT_ASSET_CLASSES, ACCOUNT_MODES
from .migrations import Migration


def _sql_in_list(values: "tuple[str, ...]") -> str:
    """Return an SQL list: ``'paper', 'live'``. Only for constants: nothing is escaped."""
    return ", ".join(f"'{v}'" for v in values)


ACCOUNTS_MIGRATIONS = (
    Migration(
        version=2,
        name="create_accounts_table",
        up_statements=[
            f"""
            CREATE TABLE IF NOT EXISTS accounts (
                account_id      TEXT PRIMARY KEY,
                account_name    TEXT NOT NULL UNIQUE,
                mode            TEXT NOT NULL CHECK (mode IN ({_sql_in_list(ACCOUNT_MODES)})),
                currency        TEXT NOT NULL,
                asset_class     TEXT NOT NULL CHECK (
                                    asset_class IN ({_sql_in_list(ACCOUNT_ASSET_CLASSES)})
                                ),
                cash            REAL NOT NULL,
                equity          REAL NOT NULL,
                buying_power    REAL NOT NULL,
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            )
            """
        ],
    ),
)
