"""Scheduled v2 rankings leave a trace in ``scheduler_job_runs``."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import main
from Business.idx_market_calendar import load_idx_market_calendar
from Business.v2_ranking_service import V2RankingService
from Core.composition_root import build_application
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from Core.init_command import run_init

    monkeypatch.setenv("DB_PATH", str(tmp_path / "app.db"))
    assert run_init(print_fn=lambda text: None) == 0
    with build_application() as graph:
        graph.notification_manager.notify = lambda event: None
        yield graph


def _jobs(app) -> list[tuple]:
    runs = SchedulerStateRepository(app.database_manager).list_all()
    return [(run.job_type, run.status, run.attempt, run.detail) for run in runs]


def _ranking(**changes):
    result = dict(signal_date="2026-12-23", ranked=3, is_rebalance=False, already_stored=False, picks=[],
                  sessions_since_rebalance=4, top=[], untraded=[])
    return lambda self, market, as_of, now: SimpleNamespace(**{**result, **changes})


def test_a_scheduled_ranking_is_in_the_job_history(app, monkeypatch) -> None:
    monkeypatch.setattr(V2RankingService, "run", _ranking())
    assert main._run_v2_command(app, ["rank", "--market", "idx"]) == 0
    assert _jobs(app) == [("v2_rank_idx", "SUCCESS", 1, None)]

    def fail(self, market, as_of, now):
        raise RuntimeError("Yahoo returned no rows")

    monkeypatch.setattr(V2RankingService, "run", fail)
    assert main._run_v2_command(app, ["rank", "--market", "us"]) == 1
    assert main._run_v2_command(app, ["rank", "--market", "us"]) == 1
    assert ("v2_rank_us", "FAILED", 2, "Yahoo returned no rows") in _jobs(app)


def test_a_ranking_of_a_past_date_is_not_a_scheduled_job(app, monkeypatch) -> None:
    monkeypatch.setattr(V2RankingService, "run", _ranking())
    assert main._run_v2_command(app, ["rank", "--market", "idx", "--as-of", "2026-11-02"]) == 0
    assert _jobs(app) == []


def _l5(tmp_path, monkeypatch, statuses: list[str]) -> tuple[int, int]:
    from Evaluation import run_eval

    calendar, day, rows = load_idx_market_calendar(env_get=lambda _k, _d: ""), date(2026, 11, 2), []
    while len(rows) < len(statuses):
        if calendar.is_trading_day(day):
            rows.append(("v2_rank_idx", day.isoformat(), statuses[len(rows)]))
        day += timedelta(days=1)
    path = tmp_path / "jobs.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE scheduler_job_runs (job_type TEXT, trading_date TEXT, status TEXT)")
        db.executemany("INSERT INTO scheduler_job_runs VALUES (?, ?, ?)", [r for r in rows if r[2]])
        db.execute("INSERT INTO scheduler_job_runs VALUES ('session_scan', '2026-09-01', 'FAILED')")  # v1
    db.close()
    monkeypatch.setenv("AIOS_EVAL_DB_PATH", str(path))
    monkeypatch.setattr(run_eval, "_DB_PATH", path)
    return run_eval.eval_l5_orchestration_baseline()


def test_l5_counts_trading_days_with_a_ranking(tmp_path, monkeypatch) -> None:
    ok = "SUCCESS"
    assert _l5(tmp_path, monkeypatch, [ok] * 6) == (1, 0)
    (tmp_path / "jobs.db").unlink()
    assert _l5(tmp_path, monkeypatch, [ok, ok, "FAILED", ok, ok, ok]) == (0, 1)
    (tmp_path / "jobs.db").unlink()
    assert _l5(tmp_path, monkeypatch, [ok, ok, "", ok, ok, ok]) == (0, 1)  # the laptop was off
    (tmp_path / "jobs.db").unlink()
    assert _l5(tmp_path, monkeypatch, [ok] * 4) == (0, 0)  # too few days to judge
