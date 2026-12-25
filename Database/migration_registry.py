"""The list of all migrations, used by ``python main.py init`` and ``doctor``.

Version numbers form one sequence over all files. Never edit or renumber a migration
that has run somewhere: add a new one with the next free number. Versions 6 and 7
were never used.
"""

from __future__ import annotations

import importlib
from typing import List, Sequence, Tuple

from .migrations import Migration

#: (domain, module, name of the tuple of migrations). Every migrations module must be in
#: this list. If one is missing, ``init`` skips its tables and ``doctor`` still reports
#: READY. Tests/test_migration_registry_complete.py checks this.
MIGRATION_MODULES: Sequence[Tuple[str, str, str]] = (
    ("watchlist", "Database.migrations_watchlist", "WATCHLIST_MIGRATIONS"),
    ("accounts", "Database.migrations_accounts", "ACCOUNTS_MIGRATIONS"),
    ("positions", "Database.migrations_positions", "POSITIONS_MIGRATIONS"),
    ("orders", "Database.migrations_orders", "ORDERS_MIGRATIONS"),
    ("trades", "Database.migrations_trades", "TRADES_MIGRATIONS"),
    ("snapshots", "Database.migrations_snapshots", "SNAPSHOTS_MIGRATIONS"),
    ("idempotency", "Database.migrations_idempotency", "IDEMPOTENCY_MIGRATIONS"),
    ("portfolio_snapshots", "Database.migrations_portfolio_snapshots", "PORTFOLIO_SNAPSHOTS_MIGRATIONS"),
    ("order_approvals", "Database.migrations_order_approvals", "ORDER_APPROVALS_MIGRATIONS"),
    ("daily_performance", "Database.migrations_daily_performance", "DAILY_PERFORMANCE_MIGRATIONS"),
    ("decision_briefs", "Database.migrations_decision_briefs", "DECISION_BRIEFS_MIGRATIONS"),
    ("risk_ledger", "Database.migrations_risk_ledger", "RISK_LEDGER_MIGRATIONS"),
    ("scheduler", "Database.migrations_scheduler", "SCHEDULER_MIGRATIONS"),
    ("telegram_control", "Database.migrations_telegram_control", "TELEGRAM_CONTROL_MIGRATIONS"),
    ("brief_approvals", "Database.migrations_brief_approvals", "BRIEF_APPROVALS_MIGRATIONS"),
    ("valuation_observations", "Database.migrations_valuation_observations", "VALUATION_OBSERVATIONS_MIGRATIONS"),
    (
        "portfolio_snapshot_valuation_status",
        "Database.migrations_portfolio_snapshot_valuation_status",
        "PORTFOLIO_SNAPSHOT_VALUATION_STATUS_MIGRATIONS",
    ),
    ("observation_window", "Database.migrations_observation_window", "OBSERVATION_WINDOW_MIGRATIONS"),
    ("sustained_use_final_review", "Database.migrations_sustained_use_final_review", "SUSTAINED_USE_FINAL_REVIEW_MIGRATIONS"),
    ("llm_output_audit", "Database.migrations_llm_output_audit", "LLM_OUTPUT_AUDIT_MIGRATIONS"),
    ("v2_rankings", "Database.migrations_v2_rankings", "V2_RANKINGS_MIGRATIONS"),
)


def all_migrations() -> List[Tuple[Migration, str]]:
    """Return all ``(Migration, domain)`` pairs, sorted by version."""
    entries: List[Tuple[Migration, str]] = []
    for domain, module_path, attr_name in MIGRATION_MODULES:
        module = importlib.import_module(module_path)
        migrations = getattr(module, attr_name)
        for migration in migrations:
            entries.append((migration, domain))
    return sorted(entries, key=lambda pair: pair[0].version)


def expected_migrations() -> List[Tuple[int, str, str]]:
    """Return ``(version, name, domain)`` of every migration, sorted by version."""
    return [(migration.version, migration.name, domain) for migration, domain in all_migrations()]