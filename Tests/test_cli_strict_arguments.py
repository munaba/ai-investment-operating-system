"""A mistyped command or option must stop, never run something else."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

import main

_REPO = Path(__file__).resolve().parent.parent


class _MustNotRun:
    def __getattr__(self, name):
        raise AssertionError(f"{name} must not be used")


@pytest.mark.parametrize("command, argv", [
    (main._run_scheduler_command, ["idx-tick", "--dry-run"]),
    (main._run_scheduler_command, ["simulate-day", "--day", "2026-12-22"]),
    (main._run_scheduler_command, ["simulate-day", "--interval-minutes", "0"]),
    (main._run_scheduler_command, ["status", "--dtae", "2026-12-22"]),
    (main._run_scan_command, ["--market", "idx", "--quick"]),
    (main._run_paper_buy_command, ["BBCA", "--allocation", "0.1", "--stoploss", "900"]),
    (main._run_paper_sell_command, ["BBCA", "--quantity", "100", "--stop-loss"]),
    (lambda app, argv: main._run_journal_decision_command(app, "TAKE", argv), ["1", "--notes", "x"]),
    (main._run_journal_close_command, ["1", "--outcome", "CLOSED_LOSS", "--exit_price", "900"]),
])
def test_unknown_options_run_nothing(command, argv, capsys) -> None:
    assert command(_MustNotRun(), argv) == 1
    out = capsys.readouterr().out
    assert "sage" in out  # "Usage: ..." is always shown


def _cli(db: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    env = {**os.environ, "DB_PATH": str(db), "PYTHONIOENCODING": "utf-8", "TELEGRAM_BOT_TOKEN": "",
           "TELEGRAM_CHAT_ID": ""}
    return subprocess.run([sys.executable, "main.py", *args], cwd=_REPO, env=env, input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)


def test_unknown_command_is_refused_instead_of_opening_the_chat(tmp_path) -> None:
    result = _cli(tmp_path / "x.db", "bakcup", stdin="hello\n")
    assert result.returncode == 2 and "Unknown command: 'bakcup'" in result.stdout


def test_init_crypto_exists_and_simulate_day_leaves_the_database_alone(tmp_path) -> None:
    db = tmp_path / "live.db"
    assert _cli(db, "init").returncode == 0
    assert "INIT-CRYPTO SUCCESS" in _cli(db, "init-crypto").stdout

    result = _cli(db, "scheduler", "simulate-day", "--date", "2026-12-22", "--interval-minutes", "240")
    assert result.returncode == 0 and "pre_market_check: attempted=True" in result.stdout
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM scheduler_job_runs").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM audit_events").fetchone() == (0,)
    finally:
        conn.close()


class _FakeApp:
    agent_name = provider_name = "fake"

    def __init__(self) -> None:
        self.agent, self.resets = self, 0

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        pass

    def chat(self, text):
        raise RuntimeError("provider down")

    def reset(self) -> None:
        self.resets += 1


def test_interactive_session_survives_bad_input(monkeypatch, capsys) -> None:
    app = _FakeApp()
    lines = iter(["auto ", "auto BBCA x", "hello"])

    def fake_input(prompt):
        try:
            return next(lines)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(main, "build_application", lambda: app)
    monkeypatch.setattr(main, "validate_runtime_environment", lambda: None)
    main.main()
    out = capsys.readouterr().out
    assert out.count("Usage: auto TICKER") == 2
    assert "Error: provider down" in out and app.resets == 1
