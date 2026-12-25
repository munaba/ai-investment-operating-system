"""``python main.py doctor``: is AIOS ready to run?

Every check ends as READY, OPTIONAL MISSING (one feature is off, the rest works) or BLOCKED (a
command will fail). Doctor only reads. It never creates the database file, so each database check
first tests that the file exists, and the checks here open it with ``mode=ro``.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Sequence

from Core.config import config
from Core.product_mode import resolve_product_mode
from Database.database_config import DatabaseConfig
from Database.migration_registry import expected_migrations as _expected_migrations

READY = "READY"
OPTIONAL_MISSING = "OPTIONAL MISSING"
BLOCKED = "BLOCKED"

#: Higher is worse.
_SEVERITY = {READY: 0, OPTIONAL_MISSING: 1, BLOCKED: 2}


def _worst(statuses: Sequence[str]) -> str:
    """The most severe status, or READY when there is none."""
    if not statuses:
        return READY
    return max(statuses, key=lambda status: _SEVERITY[status])


@dataclass
class CheckResult:
    """One line of the report. ``detail`` says why the status was chosen."""

    label: str
    status: str
    detail: str = ""


@dataclass
class Section:
    """A named group of checks. The worst check decides its status."""

    name: str
    checks: List[CheckResult] = field(default_factory=list)
    note: str = ""

    @property
    def status(self) -> str:
        return _worst([c.status for c in self.checks])


@dataclass
class DoctorReport:
    sections: List[Section] = field(default_factory=list)

    @property
    def overall_status(self) -> str:
        return _worst([s.status for s in self.sections])

    @property
    def exit_code(self) -> int:
        """1 when anything is BLOCKED. OPTIONAL MISSING is not a failure."""
        return 1 if self.overall_status == BLOCKED else 0


def _check_python_version() -> Section:
    """Reports the version only: the project declares no minimum to compare it with."""
    version_str = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    check = CheckResult(
        label="Python version",
        status=READY,
        detail=(
            f"{version_str} -- running and able to import the application. "
            "No minimum Python version is declared in source "
            "(no pyproject.toml/setup.py/setup.cfg found); minimum-version "
            "conformance is therefore UNVERIFIED, not asserted."
        ),
    )
    return Section(name="Python", checks=[check])


#: (import name, display name). AIOS cannot start without these.
_CORE_REQUIRED_PACKAGES: Sequence[tuple[str, str]] = (
    ("dotenv", "python-dotenv"),
    ("pandas", "pandas"),
)


#: (import name, display name). Only some features need these.
_OPTIONAL_FEATURE_PACKAGES: Sequence[tuple[str, str]] = (
    ("numpy", "numpy"),
    ("yfinance", "yfinance"),
)


def _is_importable(module_name: str) -> bool:
    """Looks the package up without importing it, so a broken package cannot crash doctor."""
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def _check_dependencies() -> Section:
    checks: List[CheckResult] = []

    for import_name, label in _CORE_REQUIRED_PACKAGES:
        present = _is_importable(import_name)
        checks.append(
            CheckResult(
                label=label,
                status=READY if present else BLOCKED,
                detail="importable" if present else (
                    "not installed -- required by core startup "
                    "(requirements.txt)"
                ),
            )
        )

    for import_name, label in _OPTIONAL_FEATURE_PACKAGES:
        present = _is_importable(import_name)
        checks.append(
            CheckResult(
                label=label,
                status=READY if present else OPTIONAL_MISSING,
                detail="importable" if present else "not installed -- optional feature only",
            )
        )

    return Section(name="Required Dependencies", checks=checks)


def _check_database_and_migrations(db_config: DatabaseConfig) -> tuple[Section, Section]:
    """Check the file and its migration table. ``SQLiteDatabase`` creates a missing file when it
    connects, so it is not used here."""
    db_path = Path(db_config.db_path)
    db_checks: List[CheckResult] = []

    db_checks.append(
        CheckResult(label="Path configured", status=READY, detail=f"DB_PATH -> {db_path}")
    )

    parent_dir = db_path.parent
    parent_exists = parent_dir.exists() or str(parent_dir) in ("", ".")
    db_checks.append(
        CheckResult(
            label="Directory",
            status=READY if parent_exists else OPTIONAL_MISSING,
            detail=(
                f"{parent_dir} exists" if parent_exists
                else f"{parent_dir} does not exist yet (created on first real connect)"
            ),
        )
    )

    file_exists = db_path.is_file()
    db_checks.append(
        CheckResult(
            label="Database file",
            status=READY if file_exists else OPTIONAL_MISSING,
            detail=(
                f"{db_path} exists"
                if file_exists
                else f"{db_path} does not exist -- database has not been initialized yet"
            ),
        )
    )

    database_section = Section(name="Database", checks=db_checks)

    migration_checks: List[CheckResult] = []
    if not file_exists:
        migration_checks.append(
            CheckResult(
                label="Migration status",
                status=BLOCKED,
                detail=(
                    "Database not initialized -- no migrations can have run. "
                    "Not a migration failure; run the domain migration scripts "
                    "(e.g. main.py init) or a future Activation "
                    "1.3 unified runner to initialize."
                ),
            )
        )
        return database_section, Section(name="Migrations", checks=migration_checks)

    try:
        uri = f"file:{db_path.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5.0)
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            )
            has_table = cursor.fetchone() is not None
            if not has_table:
                migration_checks.append(
                    CheckResult(
                        label="Migration metadata",
                        status=BLOCKED,
                        detail=(
                            "Database file exists but has no 'schema_migrations' "
                            "table -- migration state is unavailable/uninitialized."
                        ),
                    )
                )
            else:
                cursor.execute("SELECT version, name FROM schema_migrations")
                applied = {int(row[0]): row[1] for row in cursor.fetchall()}
                expected = _expected_migrations()
                pending = [
                    (version, name, domain)
                    for version, name, domain in expected
                    if version not in applied
                ]
                if pending:
                    pending_desc = ", ".join(
                        f"{domain}:v{version} '{name}'" for version, name, domain in pending
                    )
                    migration_checks.append(
                        CheckResult(
                            label="Migration status",
                            status=BLOCKED,
                            detail=f"{len(pending)} pending migration(s): {pending_desc}",
                        )
                    )
                else:
                    migration_checks.append(
                        CheckResult(
                            label="Migration status",
                            status=READY,
                            detail=f"current -- all {len(expected)} known migration(s) applied",
                        )
                    )
        finally:
            connection.close()
    except sqlite3.Error as exc:
        migration_checks.append(
            CheckResult(
                label="Migration status",
                status=BLOCKED,
                detail=f"Database file exists but could not be read: {exc}",
            )
        )

    return database_section, Section(name="Migrations", checks=migration_checks)


#: ``Core.composition_root`` reads the same two names when it sends a notification.
_TELEGRAM_BOT_TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
_TELEGRAM_CHAT_ID_ENV = "TELEGRAM_CHAT_ID"


def _check_telegram() -> Section:
    bot_token = config.get(_TELEGRAM_BOT_TOKEN_ENV)
    chat_id = config.get(_TELEGRAM_CHAT_ID_ENV)
    missing = [
        name
        for name, value in ((_TELEGRAM_BOT_TOKEN_ENV, bot_token), (_TELEGRAM_CHAT_ID_ENV, chat_id))
        if not value
    ]

    if not missing:
        check = CheckResult(
            label="Telegram credentials",
            status=READY,
            detail=f"{_TELEGRAM_BOT_TOKEN_ENV} and {_TELEGRAM_CHAT_ID_ENV} are both set",
        )
    else:
        # Not BLOCKED: only notifications and the bot need Telegram.
        check = CheckResult(
            label="Telegram credentials",
            status=OPTIONAL_MISSING,
            detail=(
                f"not configured (missing: {', '.join(missing)}) -- Telegram "
                "is not required by any current production command path"
            ),
        )

    section = Section(name="Telegram", checks=[check])
    return section


def _check_telegram_inbound_control_plane(db_config: DatabaseConfig) -> Section:
    """Checks for ``main.py telegram poll``: token, allowed chats, tables, poll position and last
    command. A failure becomes a BLOCKED line with the real error text."""
    checks: List[CheckResult] = []

    # BLOCKED here, but OPTIONAL MISSING in _check_telegram(): polling and replies cannot work
    # without a token.
    try:
        bot_token = config.get(_TELEGRAM_BOT_TOKEN_ENV)
        checks.append(
            CheckResult(
                label="Bot token",
                status=READY if bot_token else BLOCKED,
                detail=(
                    f"{_TELEGRAM_BOT_TOKEN_ENV} is set"
                    if bot_token
                    else f"{_TELEGRAM_BOT_TOKEN_ENV} is not set -- "
                    "`telegram poll`/`telegram status` cannot reach the Telegram API"
                ),
            )
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(CheckResult(label="Bot token", status=BLOCKED, detail=str(exc)))

    # An empty allowlist rejects every chat, so nobody can use the bot.
    try:
        from Business.telegram_allowlist_policy import load_telegram_allowlist_policy

        policy = load_telegram_allowlist_policy()
        allowed = sorted(policy.allowed_chat_ids)
        if allowed:
            checks.append(
                CheckResult(
                    label="Allowlist",
                    status=READY,
                    # Only the last digits: this output gets pasted into issues.
                    detail=f"{len(allowed)} chat id(s) authorized: {', '.join('...' + c[-3:] for c in allowed)}",
                )
            )
        else:
            checks.append(
                CheckResult(
                    label="Allowlist",
                    status=BLOCKED,
                    detail=(
                        "no TELEGRAM_ALLOWED_CHAT_IDS/TELEGRAM_CHAT_ID configured -- "
                        "fails closed: every inbound chat is REJECTED_UNAUTHORIZED"
                    ),
                )
            )
    except Exception as exc:  # noqa: BLE001
        checks.append(CheckResult(label="Allowlist", status=BLOCKED, detail=str(exc)))

    db_path = Path(db_config.db_path)
    if not db_path.is_file():
        checks.append(
            CheckResult(
                label="telegram_control tables",
                status=BLOCKED,
                detail=(
                    f"{db_path} does not exist -- database has not been initialized; "
                    "run the domain migration scripts first"
                ),
            )
        )
        return Section(name="Telegram Inbound Control Plane", checks=checks)

    try:
        uri = f"file:{db_path.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5.0)
        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN ('telegram_command_audit', 'telegram_inbound_state')"
            )
            present_tables = {row[0] for row in cursor.fetchall()}
            required_tables = {"telegram_command_audit", "telegram_inbound_state"}
            missing_tables = required_tables - present_tables

            if missing_tables:
                checks.append(
                    CheckResult(
                        label="telegram_control tables",
                        status=BLOCKED,
                        detail=(
                            f"missing table(s): {', '.join(sorted(missing_tables))} -- "
                            "run `python main.py init`"
                        ),
                    )
                )
                return Section(name="Telegram Inbound Control Plane", checks=checks)

            checks.append(
                CheckResult(
                    label="telegram_control tables",
                    status=READY,
                    detail="telegram_command_audit and telegram_inbound_state both exist",
                )
            )

            cursor.execute(
                "SELECT last_update_id, updated_at FROM telegram_inbound_state "
                "WHERE state_key = 'default'"
            )
            state_row = cursor.fetchone()
            if state_row is None:
                checks.append(
                    CheckResult(
                        label="Polling state",
                        status=OPTIONAL_MISSING,
                        detail="no offset recorded yet -- `telegram poll` has never run",
                    )
                )
            else:
                last_update_id, updated_at = state_row
                checks.append(
                    CheckResult(
                        label="Polling state",
                        status=READY,
                        detail=f"last_update_id={last_update_id} (updated_at={updated_at})",
                    )
                )

            # A failed command is shown as BLOCKED, so it does not stay hidden in the audit table.
            cursor.execute(
                "SELECT command, status, detail, received_at FROM telegram_command_audit "
                "ORDER BY id DESC LIMIT 1"
            )
            audit_row = cursor.fetchone()
            if audit_row is None:
                checks.append(
                    CheckResult(
                        label="Most recent command",
                        status=OPTIONAL_MISSING,
                        detail="no inbound commands recorded yet",
                    )
                )
            else:
                command, status, detail, received_at = audit_row
                failed_statuses = {"ERROR", "EXECUTED_REPLY_FAILED"}
                checks.append(
                    CheckResult(
                        label="Most recent command",
                        status=BLOCKED if status in failed_statuses else READY,
                        detail=(
                            f"{command!r} -> {status} at {received_at}"
                            + (f" ({detail})" if detail else "")
                        ),
                    )
                )
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001 -- a failed read becomes a BLOCKED line
        checks.append(
            CheckResult(label="telegram_control tables", status=BLOCKED, detail=str(exc))
        )

    return Section(name="Telegram Inbound Control Plane", checks=checks)


def _check_data_provider() -> Section:
    present = _is_importable("yfinance")
    if present:
        check = CheckResult(
            label="yfinance",
            status=READY,
            detail=(
                "importable. Reachability against Yahoo Finance's live "
                "service is NOT verified here -- doctor performs no network "
                "download to avoid rate limits/large transfers (Section 4.7)."
            ),
        )
    else:
        check = CheckResult(
            label="yfinance",
            status=OPTIONAL_MISSING,
            detail=(
                "not installed -- application core still starts without it, "
                "but 'scan'/'auto' need it to return real market data"
            ),
        )
    return Section(name="Market Data Provider", checks=[check])


def _check_product_mode() -> Section:
    """The product mode and what it allows."""
    status = resolve_product_mode()
    checks: List[CheckResult] = []

    checks.append(
        CheckResult(
            label="Active mode",
            status=READY if status.recognized else BLOCKED,
            detail=(
                f"AIOS_PRODUCT_MODE='{status.mode}'"
                if status.recognized
                else (
                    f"AIOS_PRODUCT_MODE='{status.mode}' is not a recognized "
                    f"product mode (known: decision_copilot). Refusing to "
                    f"guess -- treating live execution as disabled and "
                    f"broker credentials as required until this is fixed."
                )
            ),
        )
    )
    checks.append(
        CheckResult(
            label="Broker/live execution",
            status=READY if status.live_execution_disabled else BLOCKED,
            detail=(
                "disabled -- no broker adapter exists in this codebase "
                "(Activation 8 not built) and "
                "Orchestration.permission_context.PermissionContext "
                "defaults live_execution_allowed=False with no override "
                "anywhere in Core.composition_root"
                if status.live_execution_disabled
                else "NOT disabled -- this mode permits live execution"
            ),
        )
    )
    checks.append(
        CheckResult(
            label="Broker credentials",
            status=READY if not status.broker_credentials_required else OPTIONAL_MISSING,
            detail=(
                "not required -- decision_copilot never reads a broker "
                "credential and no broker connectivity check exists"
                if not status.broker_credentials_required
                else "required by this (unrecognized) mode, but none is configured"
            ),
        )
    )

    return Section(name="Product Mode", checks=checks)


def run_doctor() -> DoctorReport:
    """Run every check. Builds no application graph and sends nothing."""
    sections: List[Section] = [_check_product_mode(), _check_python_version(), _check_dependencies()]

    db_config = DatabaseConfig.from_env()
    database_section, migrations_section = _check_database_and_migrations(db_config)
    sections.append(database_section)
    sections.append(migrations_section)

    sections.append(_check_telegram())
    sections.append(_check_telegram_inbound_control_plane(db_config))
    sections.append(_check_data_provider())

    # Imported here because that module imports this one.
    from Core.self_diagnostic import run_self_diagnostic
    sections.extend(run_self_diagnostic(db_config))

    return DoctorReport(sections=sections)


def format_report(report: DoctorReport) -> str:
    lines: List[str] = []
    lines.append("AIOS DOCTOR")
    lines.append("=" * 60)
    for section in report.sections:
        lines.append("")
        lines.append(f"{section.name}")
        for check in section.checks:
            lines.append(f"  [{check.status:<16}] {check.label}")
            if check.detail:
                lines.append(f"      {check.detail}")
        lines.append(f"  -> {section.name} overall: {section.status}")

    lines.append("")
    lines.append("-" * 60)
    lines.append(f"OVERALL: {report.overall_status}")
    lines.append("-" * 60)
    return "\n".join(lines)


def run_doctor_command(print_fn: Callable[[str], None] = print) -> int:
    """Print the report and return the process exit code."""
    report = run_doctor()
    print_fn(format_report(report))
    return report.exit_code