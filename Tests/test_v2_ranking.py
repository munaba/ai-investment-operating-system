"""v2 ranking: model rule, persistence and rebalance schedule (offline)."""
from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from Business import factor_model as fm
from Business.v2_ranking_service import V2RankingService
from Database.database_config import DatabaseConfig
from Database.database_manager import DatabaseManager
from Database.migration_registry import expected_migrations
from Database.migrations import MigrationRunner
from Database.migrations_scheduler import SCHEDULER_MIGRATIONS
from Database.migrations_v2_rankings import V2_RANKINGS_MIGRATIONS
from Database.sqlite_database import SQLiteDatabase
from Repository.persistence.v2_ranking_repository import V2RankingRepository

NOW = datetime(2026, 11, 25, 1, 30, tzinfo=UTC)


def _prices(days: int = 400, n: int = 30, seed: int = 3) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2025-03-03", periods=days)
    drift = np.linspace(0.002, -0.001, n)  # S00 rises fastest, S29 falls
    close = pd.DataFrame(100 * np.cumprod(1 + rng.normal(drift, 0.01, (days, n)), axis=0),
                         index=index, columns=[f"S{i:02d}" for i in range(n)])
    return close, pd.DataFrame(1e6, index=index, columns=close.columns)


@pytest.fixture()
def repo(tmp_path: Path):
    cfg = DatabaseConfig(db_path=tmp_path / "v2.db")
    db = SQLiteDatabase(cfg)
    db.connect()
    MigrationRunner(db).apply(SCHEDULER_MIGRATIONS)
    MigrationRunner(db).apply(V2_RANKINGS_MIGRATIONS)
    yield V2RankingRepository(DatabaseManager(db, cfg))
    db.disconnect()


def _service(repo, close, volume) -> V2RankingService:
    return V2RankingService(repo, fetch=lambda market, start, end: (close, volume))


def test_rule_ranks_by_distance_above_200_day_average() -> None:
    close, volume = _prices()
    ranking = fm.rank_universe(fm.IDX, close, volume)
    expected = (close / close.rolling(200).mean() - 1).iloc[-1].sort_values(ascending=False)
    assert list(ranking.scores.index) == list(expected.index)
    assert ranking.scores.iloc[0] == pytest.approx(expected.iloc[0])
    assert ranking.signal_date == close.index[-1].date()


def test_rule_uses_no_future_data() -> None:
    close, volume = _prices()
    cut = fm.rank_universe(fm.IDX, close.iloc[:300], volume.iloc[:300])
    full_trend = (close / close.rolling(200).mean() - 1).iloc[299].sort_values(ascending=False)
    assert list(cut.scores.index) == list(full_trend.index)


def test_stocks_without_a_year_of_history_are_not_ranked() -> None:
    close, volume = _prices()
    close.loc[close.index[:-100], "S00"] = np.nan  # listed 100 sessions ago
    assert "S00" not in fm.rank_universe(fm.IDX, close, volume).scores.index


def test_bars_dated_as_of_or_later_are_ignored(repo) -> None:
    close, volume = _prices()
    as_of = close.index[-1].date()  # today's bar is a live quote
    result = _service(repo, close, volume).run(fm.IDX, as_of, NOW)
    assert result.signal_date == close.index[-2].date().isoformat()


def test_first_run_is_a_rebalance_and_stores_the_picks(repo) -> None:
    close, volume = _prices()
    result = _service(repo, close, volume).run(fm.IDX, date(2027, 1, 1), NOW)
    assert result.is_rebalance and len(result.picks) == fm.TOP_K
    stored = repo.get_ranking("idx", result.signal_date)
    assert len(stored) == result.ranked
    assert [r.symbol for r in stored if r.picked] == result.picks
    assert stored[0].rank == 1 and stored[0].model_version == fm.MODEL_VERSION


def test_rerun_for_the_same_signal_date_changes_nothing(repo) -> None:
    close, volume = _prices()
    service = _service(repo, close, volume)
    first = service.run(fm.IDX, date(2027, 1, 1), NOW)
    again = service.run(fm.IDX, date(2027, 1, 1), NOW)
    assert again.already_stored and again.picks == first.picks


def test_next_rebalance_comes_after_hold_sessions(repo) -> None:
    close, volume = _prices()
    first_cut = len(close.index) - 30
    service = V2RankingService(repo, fetch=lambda m, s, e: (close, volume))
    first = service.run(fm.IDX, close.index[first_cut].date(), NOW)  # signal = row first_cut-1
    assert first.is_rebalance
    # 19 sessions later: not yet.
    mid = service.run(fm.IDX, close.index[first_cut + 19].date(), NOW)
    assert not mid.is_rebalance and mid.picks == [] and mid.sessions_since_rebalance == 19
    # 20 sessions later: rebalance.
    due = service.run(fm.IDX, close.index[first_cut + 20].date(), NOW)
    assert due.is_rebalance and due.sessions_since_rebalance == 20
    assert repo.last_rebalance_date("idx") == due.signal_date


def test_markets_are_kept_apart(repo) -> None:
    close, volume = _prices()
    service = _service(repo, close, volume)
    service.run(fm.IDX, date(2027, 1, 1), NOW)
    us = service.run(fm.US, date(2027, 1, 1), NOW)
    assert us.is_rebalance and not us.already_stored  # its own first rebalance


def test_too_little_history_is_refused(repo) -> None:
    close, volume = _prices(days=200)
    with pytest.raises(RuntimeError, match="completed sessions"):
        _service(repo, close, volume).run(fm.IDX, date(2027, 1, 1), NOW)


def test_half_filled_session_is_refused_and_ranked_once_complete(repo) -> None:
    close, volume = _prices()
    cut = len(close.index) - 1
    assert _service(repo, close, volume).run(fm.IDX, close.index[cut].date(), NOW).ranked == 30
    partial = close.copy()
    partial.iloc[-1, 25:] = np.nan  # Yahoo has filled 25 of 30 stocks for the last session
    with pytest.raises(RuntimeError, match="only 25 stocks have complete prices, 30 on"):
        _service(repo, partial, volume).run(fm.IDX, date(2026, 11, 25), NOW)
    assert repo.get_ranking("idx", close.index[-1].date().isoformat()) == []
    full = _service(repo, close, volume).run(fm.IDX, date(2026, 11, 25), NOW)
    assert full.ranked == 30 and full.signal_date == close.index[-1].date().isoformat()


def test_a_single_missing_stock_does_not_stop_the_ranking(repo) -> None:
    close, volume = _prices()
    _service(repo, close, volume).run(fm.IDX, close.index[-1].date(), NOW)
    close.iloc[-1, 4] = np.nan
    assert _service(repo, close, volume).run(fm.IDX, date(2026, 11, 25), NOW).ranked == 29


def test_back_dated_run_cannot_add_a_rebalance(repo) -> None:
    close, volume = _prices()
    service = _service(repo, close, volume)
    first = service.run(fm.IDX, date(2026, 11, 25), NOW)
    with pytest.raises(RuntimeError, match="older than the stored"):
        service.run(fm.IDX, close.index[-60].date(), NOW)
    assert repo.last_rebalance_date("idx") == first.signal_date
    assert repo.last_rebalance_date("idx", before=first.signal_date) is None


def test_future_as_of_still_ignores_todays_live_bar(repo) -> None:
    close, volume = _prices()
    now = datetime.combine(close.index[-1].date(), datetime.min.time(), tzinfo=UTC).replace(hour=4)
    result = _service(repo, close, volume).run(fm.IDX, date(2027, 1, 1), now)
    assert result.signal_date == close.index[-2].date().isoformat()


def test_finished_rebalance_is_recorded_once_and_read_back(repo, tmp_path) -> None:
    from Evaluation.v2_evaluation import load_outcomes

    close, volume = _prices()
    volume["S03"] = 0.0
    service = _service(repo, close, volume)
    first = service.run(fm.IDX, close.index[-30].date(), NOW)
    assert repo.rebalances_without_outcome("idx") == [first.signal_date]  # nothing has finished yet
    service.run(fm.IDX, date(2026, 11, 25), NOW)
    window = load_outcomes(tmp_path / "v2.db")["idx", first.signal_date]
    expected = fm.holding_window(close, volume, date.fromisoformat(first.signal_date), list(window.prices.index))
    assert (window.entry_date, window.exit_date) == (expected.entry_date, expected.exit_date)
    pd.testing.assert_frame_equal(window.prices, expected.prices, check_names=False)
    assert not window.prices.loc["S03", "tradable"]

    changed = _service(repo, close * 3 + 1, volume)  # Yahoo revises its history
    changed.run(fm.IDX, date(2026, 11, 25), NOW)
    pd.testing.assert_frame_equal(load_outcomes(tmp_path / "v2.db")["idx", first.signal_date].prices, window.prices)


def test_outcome_waits_until_the_exit_session_is_filled(repo) -> None:
    close, volume = _prices()
    first = _service(repo, close, volume).run(fm.IDX, close.index[-22].date(), NOW)  # exit = second to last row
    partial = close.copy()
    partial.iloc[-2, 5:] = np.nan
    with pytest.raises(RuntimeError):
        _service(repo, partial, volume).run(fm.IDX, close.index[-1].date(), NOW)
    assert repo.rebalances_without_outcome("idx") == [first.signal_date]
    _service(repo, close, volume).run(fm.IDX, close.index[-1].date(), NOW)
    assert first.signal_date not in repo.rebalances_without_outcome("idx")


def test_ranking_still_works_before_the_outcome_migration(repo, capsys, monkeypatch) -> None:
    import main
    from Business import v2_ranking_service as svc_module

    repo._execute("DROP TABLE v2_outcomes")
    close, volume = _prices()
    volume["S00"] = 0.0  # ranked first, but suspended
    monkeypatch.setattr(svc_module, "yahoo_panel", lambda market, start, end: (close, volume))
    notifier = _FakeNotifier()
    app = type("App", (), {"database_manager": repo._database_manager, "notification_manager": notifier})()
    assert main._run_v2_command(app, ["rank", "--market", "idx"]) == 0
    out = capsys.readouterr().out
    assert "python main.py init" in out and "cannot be bought: S00" in out
    assert "cannot be bought: S00" in notifier.sent[0].message


def test_migration_is_registered_with_a_new_version() -> None:
    versions = [v for v, _, _ in expected_migrations()]
    assert {35, 36} <= set(versions) and len(versions) == len(set(versions))


class _FakeNotifier:
    def __init__(self) -> None:
        self.sent = []

    def notify(self, event) -> None:
        self.sent.append(event)


def test_cli_ranks_stores_and_notifies_once(repo, monkeypatch, capsys) -> None:
    import main
    from Business import v2_ranking_service as svc_module

    close, volume = _prices()
    monkeypatch.setattr(svc_module, "yahoo_panel", lambda market, start, end: (close, volume))
    notifier = _FakeNotifier()
    app = type("App", (), {"database_manager": repo._database_manager, "notification_manager": notifier})()

    assert main._run_v2_command(app, ["rank", "--market", "us", "--as-of", "2027-01-01"]) == 0
    out = capsys.readouterr().out
    assert "rebalance=True" in out and "picks" in out
    assert len(notifier.sent) == 1 and "AIOS v2 picks US" in notifier.sent[0].title
    assert "\n1. " in notifier.sent[0].message

    # Same signal date again: nothing new, no second notification.
    assert main._run_v2_command(app, ["rank", "--market", "us", "--as-of", "2027-01-01"]) == 0
    assert len(notifier.sent) == 1


class _FlakyNotifier(_FakeNotifier):
    def __init__(self, fail: bool) -> None:
        super().__init__()
        self.fail = fail

    def notify(self, event) -> None:
        if self.fail:
            raise RuntimeError("telegram down")
        super().notify(event)


def test_cli_failed_notification_exits_nonzero_and_is_retried_once(repo, monkeypatch, capsys) -> None:
    import main
    from Business import v2_ranking_service as svc_module

    close, volume = _prices()
    monkeypatch.setattr(svc_module, "yahoo_panel", lambda market, start, end: (close, volume))
    notifier = _FlakyNotifier(fail=True)
    app = type("App", (), {"database_manager": repo._database_manager, "notification_manager": notifier})()
    argv = ["rank", "--market", "us", "--as-of", "2027-01-01"]

    assert main._run_v2_command(app, argv) == 1  # picks stored, send failed: visible
    assert "notification failed" in capsys.readouterr().out
    assert notifier.sent == []

    notifier.fail = False
    assert main._run_v2_command(app, argv) == 0  # same signal date: send is retried
    assert len(notifier.sent) == 1 and "AIOS v2 picks US" in notifier.sent[0].title

    assert main._run_v2_command(app, argv) == 0  # delivered: never sent twice
    assert len(notifier.sent) == 1


def test_cli_undelivered_picks_are_sent_by_the_next_days_run(repo, monkeypatch) -> None:
    import main
    from Business import v2_ranking_service as svc_module

    close, volume = _prices()
    monkeypatch.setattr(svc_module, "yahoo_panel", lambda market, start, end: (close, volume))
    notifier = _FlakyNotifier(fail=True)
    app = type("App", (), {"database_manager": repo._database_manager, "notification_manager": notifier})()
    rank = lambda day: main._run_v2_command(app, ["rank", "--market", "idx", "--as-of", day.date().isoformat()])

    assert rank(close.index[-2]) == 1  # rebalance day, Telegram down
    rebalance_date = close.index[-3].date().isoformat()
    picks = repo.picks_on("idx", rebalance_date)
    notifier.fail = False
    assert rank(close.index[-1]) == 0  # next day: no rebalance, but the picks go out
    assert len(notifier.sent) == 1 and notifier.sent[0].metadata["picks"] == picks
    assert rebalance_date in notifier.sent[0].message
    assert rank(close.index[-1]) == 0
    assert len(notifier.sent) == 1


def test_cli_rejects_bad_arguments(capsys) -> None:
    import main

    app = object()
    assert main._run_v2_command(app, []) == 2
    assert main._run_v2_command(app, ["rank", "--market", "jp"]) == 2
    assert main._run_v2_command(app, ["rank", "--market", "idx", "--as-of", "yesterday"]) == 2
    assert "Usage" in capsys.readouterr().out
