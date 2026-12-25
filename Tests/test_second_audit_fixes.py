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

def test_live_secrets_are_not_visible_to_tests() -> None:
    from Core.config import config

    assert not config.get("TELEGRAM_BOT_TOKEN") and not config.get("TELEGRAM_CHAT_ID")
    assert logging.getLogger("Core.composition_root").handlers
