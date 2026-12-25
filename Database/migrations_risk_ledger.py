"""Tables ``risk_limits`` and ``journal_entries``.

``risk_limits`` has one row, ``'default'``. ``max_risk_per_trade_percent`` is a percentage
of ``reference_capital``, ``max_daily_loss`` is an amount, and ``allowed_symbols`` is a
comma-separated list. In ``journal_entries`` the decision is fixed; ``outcome_status``,
``exit_price``, ``realized_r`` and ``closed_at`` are NULL until an outcome is recorded.
"""

from __future__ import annotations

from .migrations import Migration

RISK_LEDGER_MIGRATIONS = (
    Migration(
        version=20,
        name="create_risk_limits_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS risk_limits (
                id                          TEXT PRIMARY KEY,
                reference_capital           REAL NOT NULL,
                max_risk_per_trade_percent  REAL NOT NULL,
                max_daily_loss              REAL NOT NULL,
                max_trades_per_day          INTEGER NOT NULL,
                loss_streak_cooldown        INTEGER NOT NULL,
                allowed_symbols             TEXT,
                updated_at                  TEXT NOT NULL
            )
            """,
        ],
    ),
    Migration(
        version=21,
        name="create_journal_entries_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS journal_entries (
                entry_id            INTEGER PRIMARY KEY AUTOINCREMENT,
                brief_id            INTEGER NOT NULL REFERENCES decision_briefs(brief_id),
                symbol              TEXT NOT NULL,
                decision            TEXT NOT NULL CHECK (decision IN ('TAKE', 'SKIP', 'WAIT')),
                decided_at          TEXT NOT NULL,
                note                TEXT,
                risk_policy_status  TEXT NOT NULL CHECK (risk_policy_status IN ('ACCEPTED', 'RISK_REJECTED')),
                risk_policy_reason  TEXT,
                planned_r           REAL,
                outcome_status      TEXT CHECK (
                                        outcome_status IS NULL OR outcome_status IN (
                                            'OPEN', 'CLOSED_WIN', 'CLOSED_LOSS', 'CLOSED_BREAKEVEN'
                                        )
                                     ),
                exit_price          REAL,
                realized_r          REAL,
                closed_at           TEXT,
                created_at          TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_journal_entries_symbol_decided_at
            ON journal_entries (symbol, decided_at)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_journal_entries_brief_id
            ON journal_entries (brief_id)
            """,
        ],
    ),
)