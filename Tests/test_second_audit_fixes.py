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
