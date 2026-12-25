"""Regressions found by the audit of 2026-12-25."""
from __future__ import annotations

import logging
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import main
from Business.notification_dedup_policy import DedupState, NotificationDedupPolicy
from Core import composition_root
from Core.composition_root import build_application
from Core.exceptions import ConfigurationError, ValidationError
from Orchestration.tool_result import ToolResult

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from Core.init_command import run_init

    monkeypatch.setenv("DB_PATH", str(tmp_path / "app.db"))
    assert run_init(print_fn=lambda text: None) == 0
    with build_application() as graph:
        graph.notification_manager.notify = lambda event: None
        yield graph


# --- AI provider -------------------------------------------------------------

def test_chat_words_never_switch_away_from_the_chosen_provider() -> None:
    # A fresh process: the provider registry lives as long as the process.
    code = (
        "from Core.composition_root import build_application\n"
        "from Agents.requirement_inference import infer_requirement\n"
        "app = build_application(provider_kind='ollama').__enter__()\n"
        "assert infer_requirement('analisa saham BBCA') is not None\n"
        "print('PROVIDERS', app.provider_manager.list())\n"
        "print('CHART READER', app.runtime_analysis_pipeline._vision_pipeline)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=_REPO, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=60, check=True)
    assert "PROVIDERS ['ollama']" in result.stdout
    assert "CHART READER None" in result.stdout  # it sends chart images to Gemini


# --- log ---------------------------------------------------------------------

def test_all_loggers_share_one_log_file_so_it_can_rotate(tmp_path) -> None:
    code = (
        "import Core.logger as L\n"
        "L._MAX_BYTES = 2000\n"
        "a, b = L.get_logger('a'), L.get_logger('b')\n"
        "for i in range(60): a.debug('x' * 40); b.info('y' * 40)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                            check=True, env={**os.environ, "PYTHONPATH": str(_REPO)})
    assert (tmp_path / "logs" / "app.log").stat().st_size <= 2000
    assert (tmp_path / "logs" / "app.log.1").exists()
    assert "DEBUG" in (tmp_path / "logs" / "app.log.1").read_text(encoding="utf-8")
    assert "DEBUG" not in result.stdout and "INFO" in result.stdout


def test_a_reported_error_shows_its_traceback_only_in_the_file(tmp_path) -> None:
    code = (
        "import Core.logger as L\n"
        "for name in ('__main__', 'other'):\n"
        "    try: raise ValueError('boom ' + name)\n"
        "    except ValueError: L.get_logger(name).error('failed', exc_info=True)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                            check=True, env={**os.environ, "PYTHONPATH": str(_REPO)})
    assert "boom __main__" not in result.stdout and "boom other" in result.stdout
    assert "boom __main__" in (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")


# --- paper trading -----------------------------------------------------------

def test_paper_order_waits_for_another_writer(app, tmp_path) -> None:
    app.account_repository.get_by_id("paper")
    other = sqlite3.connect(tmp_path / "app.db", isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    threading.Thread(target=lambda: (time.sleep(0.5), other.execute("COMMIT"), other.close())).start()
    started = time.monotonic()
    with app.order_idempotency_repository.transaction():
        assert time.monotonic() - started >= 0.3  # the lock is taken before anything is read


def _forex(app, price: float) -> None:
    from Core.bootstrap import ensure_default_forex_account

    ensure_default_forex_account(app.account_repository)
    app.unrealized_pnl_engine._market_price_tool = SimpleNamespace(
        execute=lambda context: ToolResult(success=True, output={"price": price}, error=None, metadata={}))


def _order(app, **changes):
    return app.paper_trading_engine.submit_order(**{**dict(
        account_id="forex-usd", symbol="EUR/USD", action="SELL", quantity=10_000.0, requested_price=1.10,
        executed_at="2026-12-23T10:00:00+00:00", signal_evidence={"x": 1}, user_approval=True, idempotency_key="1",
        stop_loss=1.12), **changes})


def test_forex_short_opens_and_gains_when_the_price_falls(app, monkeypatch) -> None:
    monkeypatch.setenv("AIOS_MARKET", "forex")
    _forex(app, price=1.05)
    start = app.account_repository.get_by_id("forex-usd").equity
    _order(app)
    assert app.position_repository.get_open_position("forex-usd", "EUR/USD").direction == "SHORT"
    snapshot = app.portfolio_snapshot_service.take_snapshot("forex-usd")
    assert snapshot.unrealized_pnl == pytest.approx(500.0)
    assert snapshot.equity == pytest.approx(start + 500.0)


def test_stocks_still_cannot_be_sold_short(app) -> None:
    with pytest.raises(ValidationError):
        _order(app, account_id="paper", symbol="BBCA", quantity=100.0, requested_price=9_500.0, stop_loss=None)


# --- risk limits and kill switches -------------------------------------------

def _idx(app, action, key, **changes):
    return _order(app, **{**dict(account_id="paper", symbol="BBCA", action=action, quantity=100.0,
                                 requested_price=9_500.0, stop_loss=None, idempotency_key=key), **changes})


def test_order_limit_blocks_a_big_buy_but_never_closing_a_position(app) -> None:
    _idx(app, "BUY", "a")
    app.paper_trading_engine._max_order_value = 500_000.0
    with pytest.raises(ValidationError, match="exceeds risk limit"):
        _idx(app, "BUY", "b")
    _idx(app, "SELL", "c")  # 950,000: over the limit, but it closes the position
    assert app.position_repository.get_open_position("paper", "BBCA") is None


@pytest.mark.parametrize("limit, value, message", [
    ("_max_order_value", 5_000.0, "exceeds risk limit"),
    ("_max_position_value", 5_000.0, "Max position value"),
    ("_max_daily_loss", 50.0, "Daily loss limit"),
])
def test_limits_stop_a_new_forex_short_but_not_covering_one(app, monkeypatch, limit, value, message) -> None:
    monkeypatch.setenv("AIOS_MARKET", "forex")
    _forex(app, price=1.10)
    _order(app, idempotency_key="1")
    _order(app, idempotency_key="2", action="BUY", requested_price=1.11)  # realized loss of 100
    _order(app, idempotency_key="3")
    setattr(app.paper_trading_engine, limit, value)
    with pytest.raises(ValidationError, match=message):
        _order(app, idempotency_key="4")  # a SELL that enlarges the short
    _order(app, idempotency_key="5", action="BUY")  # a BUY that covers it
    assert app.position_repository.get_open_position("forex-usd", "EUR/USD") is None


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
@pytest.mark.parametrize("name", ["RISK_MAX_ORDER_VALUE", "RISK_MAX_DAILY_LOSS", "RISK_MAX_POSITION_VALUE"])
def test_a_limit_must_be_a_real_number(monkeypatch, name, value) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name):
        build_application()


def test_misspelled_market_in_the_kill_switch_stops_the_application(monkeypatch) -> None:
    monkeypatch.setenv("MARKET_KILL_SWITCH_MARKETS", "idx,uss")
    with pytest.raises(ConfigurationError, match="unknown market uss"):
        build_application()


def test_unknown_symbol_in_the_kill_switch_is_reported(monkeypatch) -> None:
    logged = []
    monkeypatch.setattr(composition_root.logger, "warning", lambda text, *args: logged.append(text % args))
    monkeypatch.setenv("SYMBOL_KILL_SWITCH_SYMBOLS", "bbca.jk, AAPL, BTC-USD, EUR/USD, BBCCA")
    assert composition_root._halted_symbols() == {"BBCA", "AAPL", "BTC-USD", "EUR/USD", "BBCCA"}
    assert len(logged) == 1 and ": BBCCA is not in any" in logged[0]


@pytest.mark.parametrize("symbol", ["BBCA", "bbca.jk"])
def test_halted_stock_is_blocked_under_both_of_its_names(app, symbol) -> None:
    app.paper_trading_engine._halted_symbols = frozenset({"BBCA"})
    with pytest.raises(ValidationError, match="Symbol kill switch"):
        _idx(app, "BUY", "a", symbol=symbol)


def test_doctor_does_not_print_whole_chat_ids(monkeypatch, tmp_path) -> None:
    from Core.doctor import _check_telegram_inbound_control_plane
    from Database.database_config import DatabaseConfig

    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "123456789,987654321")
    text = str(_check_telegram_inbound_control_plane(DatabaseConfig(db_path=tmp_path / "none.db")))
    assert "2 chat id(s) authorized: ...789, ...321" in text
    assert "123456789" not in text and "987654321" not in text


# --- scan notifications ------------------------------------------------------

def test_unchanged_scan_stays_silent_after_the_rate_limit_has_passed() -> None:
    now = datetime(2026, 12, 23, 6, 0, tzinfo=UTC)
    state = DedupState("scan", last_signature="same", last_sent_at=(now - timedelta(hours=5)).isoformat())
    policy = NotificationDedupPolicy(min_interval_seconds=1800.0)
    assert policy.evaluate(state=state, new_signature="same", now=now).action != "SEND"
    assert policy.evaluate(state=state, new_signature="other", now=now).action == "SEND"


# --- command line ------------------------------------------------------------

def test_us_scan_is_refused_while_the_watchlist_holds_idx_stocks(app, capsys, monkeypatch) -> None:
    app.watchlist_repository.add("BBCA")
    monkeypatch.setattr(app.manual_scan_service, "run_scan", lambda at: pytest.fail("must not scan"))
    assert main._run_scan_command(app, ["--market", "us"]) == 1
    assert "BBCA" in capsys.readouterr().out


def test_watchlist_accepts_only_tickers_and_tells_what_it_removed(app, capsys) -> None:
    assert main._run_watchlist_command(app, ["add", "BBCA", "b@d"]) == 1
    assert app.watchlist_repository.list_all() == []
    assert main._run_watchlist_command(app, ["add", "bbca", "BRK-B", "BTC-USD", "EUR/USD"]) == 0
    capsys.readouterr()
    assert main._run_watchlist_command(app, ["remove", "BBCA", "NOPE"]) == 1
    out = capsys.readouterr().out
    assert "Removed from watchlist: BBCA" in out and "Not on the watchlist: NOPE" in out


@pytest.mark.parametrize("command, argv, text", [
    (main._run_scheduler_command, ["tick", "--dry-run"], "Unknown tick argument"),
    (main._run_scheduler_command, ["status", "--date", "nope"], "Invalid --date"),
    (main._run_paper_command, ["buy", "BBCA", "--allocation", "nan"], "Invalid --allocation"),
])
def test_bad_values_are_refused_without_a_traceback(app, capsys, command, argv, text) -> None:
    assert command(app, argv) == 1
    assert text in capsys.readouterr().out


def test_live_secrets_are_not_visible_to_tests() -> None:
    from Core.config import config

    assert not config.get("TELEGRAM_BOT_TOKEN") and not config.get("TELEGRAM_CHAT_ID")
    assert logging.getLogger("Core.composition_root").handlers
