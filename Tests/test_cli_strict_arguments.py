"""A mistyped command or option must stop, never run something else."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import main

_REPO = Path(__file__).resolve().parent.parent


_LIMITS = ["--capital", "1", "--max-risk-pct", "1", "--max-daily-loss", "1", "--max-trades", "1", "--cooldown", "1"]


class _MustNotRun:
    """An application whose services may be looked up but not called."""

    def __getattr__(self, name):
        return self

    def __call__(self, *args, **kwargs):
        raise AssertionError(f"must not be called: {args} {kwargs}")


@pytest.mark.parametrize("command, argv", [
    (main._run_scheduler_command, ["idx-tick", "--dry-run"]),
    (main._run_scheduler_command, ["status", "--dtae", "2026-12-22"]),
    (main._run_scan_command, ["--quick"]),
    (main._run_paper_command, ["buy", "BBCA", "--allocation", "0.1", "--stoploss", "900"]),
    (main._run_paper_command, ["sell", "BBCA", "--quantity", "100", "--stop-loss"]),
    (main._run_journal_command, ["take", "1", "--notes", "x"]),
    (main._run_journal_command, ["close", "1", "--outcome", "CLOSED_LOSS", "--exit_price", "900"]),
    (main._run_risk_limits_command, ["set", *_LIMITS, "--symbol", "BBCA"]),
    (main._run_brief_command, ["BBCA", "--stop-loss-pct", "5"]),
    (main._run_observation_window_command, ["open", "--start", "a", "--end", "b", "--timezone", "c", "--notes", "x"]),
    (main._run_sustained_use_final_command, ["decide", "--decision", "CONTINUE", "--window", "3"]),
])
def test_unknown_options_run_nothing(command, argv, capsys) -> None:
    assert command(_MustNotRun(), argv) == 1
    out = capsys.readouterr().out
    assert "sage" in out  # "Usage: ..." is always shown


@pytest.mark.parametrize("command, argv", [
    (main._run_risk_limits_command, ["set", *_LIMITS[:1], "nan", *_LIMITS[2:]]),
    (main._run_journal_command, ["show", "x"]),
    (main._run_report_command, ["sustained-use-final", "--window-id", "1"]),
    (main._run_report_command, ["sustained-use", "paper-id", "x"]),
])
def test_a_value_that_is_not_a_number_is_refused(command, argv, capsys) -> None:
    assert command(_MustNotRun(), argv) == 1
    assert capsys.readouterr().out.startswith("Invalid ")


def _cli(db: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    env = {**os.environ, "DB_PATH": str(db), "PYTHONIOENCODING": "utf-8", "TELEGRAM_BOT_TOKEN": "",
           "TELEGRAM_CHAT_ID": ""}
    return subprocess.run([sys.executable, "main.py", *args], cwd=_REPO, env=env, input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)


def test_unknown_command_is_refused(tmp_path) -> None:
    result = _cli(tmp_path / "x.db", "bakcup")
    assert result.returncode == 2 and "Unknown command: 'bakcup'" in result.stdout


def test_no_command_lists_the_commands_and_builds_nothing(monkeypatch, capsys) -> None:
    monkeypatch.setattr(main, "build_application", lambda: pytest.fail("must not build"))
    assert main.main([]) == 2
    out = capsys.readouterr().out
    assert "Usage" in out and " v2 " in out and " backup " in out


def test_other_markets_are_gone_from_the_command_line(capsys) -> None:
    """US, forex and crypto paper trading was removed; the flag must not be skipped silently."""
    assert not {"init-us", "init-forex", "init-crypto"} & {*main._COMMANDS, *main._STANDALONE_COMMANDS}
    order = ["buy", "BTC-USD", "--allocation", "0.1", "--market", "crypto"]
    assert main._run_paper_command(_MustNotRun(), order) == 1
    assert "Usage" in capsys.readouterr().out
