"""Regression tests for the git binary used by the baseline updater.

A git bundled under WindowsApps cannot be spawned from Python on this host
(PermissionError [WinError 5]); the update script must resolve a launchable
git just like the dashboard publisher does.
"""
from __future__ import annotations

import sys
from pathlib import Path

_EVAL_DIR = Path(__file__).resolve().parent.parent / "Evaluation"
if str(_EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(_EVAL_DIR))

import update_baseline  # noqa: E402


def test_windowsapps_git_on_path_falls_back_to_system_git(monkeypatch, tmp_path: Path) -> None:
    fake_git = tmp_path / "git.exe"
    fake_git.write_text("", encoding="utf-8")
    monkeypatch.setattr(update_baseline.shutil, "which", lambda _: r"C:\Program Files\WindowsApps\Hermes\git.exe")
    monkeypatch.setattr(update_baseline, "_SYSTEM_GIT_PATHS", (str(fake_git),))
    monkeypatch.setattr(update_baseline.os, "name", "nt")

    assert update_baseline._git_executable() == str(fake_git)


def test_launchable_git_on_path_is_kept(monkeypatch) -> None:
    monkeypatch.setattr(update_baseline.shutil, "which", lambda _: "/usr/bin/git")
    monkeypatch.setattr(update_baseline.os, "name", "posix")

    assert update_baseline._git_executable() == "/usr/bin/git"


def test_current_commit_uses_resolved_git(monkeypatch) -> None:
    calls: list[list[str]] = []

    class Result:
        returncode = 0
        stdout = "abc1234\n"
        stderr = ""

    def fake_run(cmd, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(cmd))
        return Result()

    monkeypatch.setattr(update_baseline, "_git_executable", lambda: r"C:\real\git.exe")
    monkeypatch.setattr(update_baseline.subprocess, "run", fake_run)

    assert update_baseline.current_commit() == "abc1234"
    assert calls[0] == [r"C:\real\git.exe", "rev-parse", "HEAD"]


def test_current_commit_raises_when_git_fails(monkeypatch) -> None:
    """A failed rev-parse must not write a baseline with an empty commit."""
    class Result:
        returncode = 128
        stdout = ""
        stderr = "fatal: not a git repository\n"

    monkeypatch.setattr(
        update_baseline.subprocess, "run", lambda cmd, **kwargs: Result()
    )

    try:
        update_baseline.current_commit()
    except RuntimeError as exc:
        assert "rev-parse" in str(exc)
    else:
        raise AssertionError("current_commit() must raise when git fails")
