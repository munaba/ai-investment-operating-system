"""A mistyped command or option must stop, never run something else."""
from __future__ import annotations

import os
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
    (main._run_scheduler_command, ["status", "--dtae", "2026-12-22"]),
    (main._run_scan_command, ["--quick"]),
    (main._run_paper_command, ["buy", "BBCA", "--allocation", "0.1", "--stoploss", "900"]),
    (main._run_paper_command, ["sell", "BBCA", "--quantity", "100", "--stop-loss"]),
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
