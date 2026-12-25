"""``scheduler idx-tick``: trading-day check, calendar alert, and no v1 jobs."""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from Business.idx_market_calendar import load_idx_market_calendar
from Business.notification_dedup_policy import NotificationDedupPolicy
from Database.database_config import DatabaseConfig
from Database.database_manager import DatabaseManager
from Database.migrations import MigrationRunner
from Database.migrations_scheduler import SCHEDULER_MIGRATIONS
from Database.sqlite_database import SQLiteDatabase
from Orchestration.idx_daily_scheduler import IDXDailyScheduler
from Repository.persistence.audit_event_repository import AuditEventRepository
from Repository.persistence.notification_dedup_repository import NotificationDedupRepository
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository
from Services.health_audit_service import HealthAuditService

_REPO = Path(__file__).resolve().parent.parent


class _Notifier:
    def __init__(self) -> None:
        self.sent, self.error = [], None

    def notify(self, event) -> None:
        if self.error:
            raise self.error
        self.sent.append(event)


class _Stack:
    def __init__(self, db_path: Path) -> None:
        config = DatabaseConfig(db_path=db_path)
        self.db = SQLiteDatabase(config)
        self.db.connect()
        MigrationRunner(self.db).apply(SCHEDULER_MIGRATIONS)
        manager = DatabaseManager(self.db, config)
        self.notifier = _Notifier()
        self.calendar = load_idx_market_calendar()
        self.jobs = SchedulerStateRepository(manager)
        self.dedup = NotificationDedupRepository(manager)
        self.audit = AuditEventRepository(manager)
        self.scheduler = IDXDailyScheduler(
            self.calendar, self.dedup, NotificationDedupPolicy(min_interval_seconds=1800.0), self.audit, self.notifier
        )


@pytest.fixture
def stack(tmp_path):
    stack = _Stack(tmp_path / "scheduler.db")
    yield stack
    stack.db.close_all()


@pytest.mark.parametrize("moment, date, session, trading_day", [
    ("2026-12-22T10:00:00+07:00", "2026-12-22", "regular", True),
    ("2026-12-21T23:30:00+00:00", "2026-12-22", "closed", True),  # 06:30 WIB, already Tuesday there
    ("2026-12-19T10:00:00+07:00", "2026-12-19", "closed", False),  # Saturday
    ("2026-12-25T10:00:00+07:00", "2026-12-25", "closed", False),  # Christmas
])
def test_tick_reports_the_trading_day_and_writes_nothing(stack, moment, date, session, trading_day):
    result = stack.scheduler.tick(datetime.fromisoformat(moment))
    assert (result.trading_date, result.session, result.trading_day) == (date, session, trading_day)
    assert stack.notifier.sent == [] and stack.audit.list_all() == [] and stack.jobs.list_all() == []


def test_a_year_without_holidays_alerts_once_and_counts_as_closed(stack):
    monday = datetime(2099, 1, 5, 2, 30, tzinfo=timezone.utc)
    assert stack.scheduler.tick(monday).trading_day is False
    stack.scheduler.tick(monday + timedelta(days=1))
    assert [e.title for e in stack.notifier.sent] == ["IDX Calendar: 2099 not covered"]


def test_a_failed_calendar_alert_is_recorded_and_sent_on_a_later_tick(stack):
    monday = datetime(2099, 1, 5, 2, 30, tzinfo=timezone.utc)
    stack.notifier.error = RuntimeError("telegram down")
    stack.scheduler.tick(monday)  # must not raise
    stack.notifier.error = None
    stack.scheduler.tick(monday + timedelta(minutes=5))
    assert len(stack.notifier.sent) == 1
    assert [e.event_type for e in stack.audit.list_all()] == ["notification_failed", "notification_sent"]


def test_status_still_shows_the_recorded_v1_jobs(stack):
    stack.jobs.start("session_scan", "2026-12-23", started_at="2026-12-23T02:00:00+00:00")
    stack.audit.record("job_started", created_at="2026-12-23T02:00:00+00:00", payload={})
    service = HealthAuditService(stack.jobs, stack.dedup, stack.audit, stack.calendar)
    snapshot = service.get_snapshot(trading_date="2026-12-23")
    assert [j.job_type for j in snapshot.jobs] == ["session_scan"] and len(snapshot.recent_events) == 1


def test_the_real_command_runs_no_v1_job_and_the_wrapper_reads_its_output(tmp_path, monkeypatch):
    """Regression for the retirement: this command used to scan every 5 minutes."""
    db = tmp_path / "live.db"
    env = {**os.environ, "DB_PATH": str(db), "PYTHONIOENCODING": "utf-8", "TELEGRAM_BOT_TOKEN": "",
           "TELEGRAM_CHAT_ID": ""}

    def cli(*args: str) -> str:
        done = subprocess.run([sys.executable, "main.py", *args], cwd=_REPO, env=env, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    cli("init")
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT OR IGNORE INTO watchlist (ticker, added_at) VALUES ('BBCA', '2026-01-01')")
        conn.commit()
    monkeypatch.setenv("AIOS_WRAPPER_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("aios_idx_tick_contract", _REPO / "ops/hermes/aios_idx_tick.py")
    wrapper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wrapper)
    for moment, trading_day in (("2026-12-22T10:00:00+07:00", "True"), ("2026-12-22T15:55:00+07:00", "True"),
                                ("2026-12-25T10:00:00+07:00", "False")):
        out = cli("scheduler", "idx-tick", "--now", moment)
        assert wrapper.TICK_RE.search(out)[1] == trading_day
    with closing(sqlite3.connect(db)) as conn:
        for table in ("ranking_snapshots", "scheduler_job_runs", "audit_events", "notification_dedup_state"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,), table
