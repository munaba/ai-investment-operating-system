"""ops/hermes/aios_idx_tick.py main(): the tick's output, closing steps, ranking retry.

Every collaborator that starts a process is a stub here: the real ones back up
and publish the live database.
"""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

WRAPPER = Path(__file__).resolve().parents[1] / "ops" / "hermes" / "aios_idx_tick.py"
TICK_OUT = "IDX SCHEDULER TICK  now=x  trading_date=x  session=regular  trading_day={}\n"


@pytest.fixture
def wrapper(tmp_path, monkeypatch):
    monkeypatch.setenv("AIOS_WRAPPER_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("aios_idx_tick_under_test", WRAPPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.aios_v2_rank, "STATE_DIR", tmp_path)
    monkeypatch.setattr(mod.aios_v2_rank, "LOG", tmp_path / "v2_rank.log")
    assert mod.STATE_DIR == tmp_path  # never touch the live state dir
    return mod


class Steps:
    """Stub backup/publish/rank that record their calls."""

    def __init__(self, backup_ok=True, publish_ok=True, rank_rc=0):
        self.calls, self.backup_ok, self.publish_ok, self.rank_rc = [], backup_ok, publish_ok, rank_rc

    def kwargs(self):
        def step(name):
            def run():
                self.calls.append(name)
                return getattr(self, f"{name}_ok"), f"{name} output"
            return run

        def rank(market):
            self.calls.append(f"rank {market}")
            return self.rank_rc

        return dict(backup=step("backup"), publish=step("publish"), rank=rank)


def tick_ok():
    return 0, "a log line\n" + TICK_OUT.format(True), ""


def tick_closed():
    return 0, TICK_OUT.format(False), ""


def tick_failed():
    return 1, "", "RuntimeError: database is locked"


def done(mod, day):
    mod.save_state({"backup_done": day, "publish_done": day})


def at(mod, day, hh, mm):
    return datetime(2026, 12, day, hh, mm, tzinfo=mod.WIB)


@pytest.mark.parametrize("result, message", [
    ((1, "", "boom"), "rc=1"),
    ((0, TICK_OUT.format(True), "Traceback (most recent call last)"), "Traceback in output"),
    ((0, "IDX SCHEDULER TICK  now=x\n", ""), "unrecognised idx-tick output"),
])
def test_a_broken_tick_alerts(wrapper, capsys, result, message):
    done(wrapper, "2026-12-21")
    assert wrapper.main(now=at(wrapper, 22, 10, 0), tick=lambda: result, **Steps().kwargs()) == 1
    assert message in capsys.readouterr().out


def test_a_normal_tick_is_silent(wrapper, capsys):
    done(wrapper, "2026-12-21")
    assert wrapper.main(now=at(wrapper, 22, 10, 0), tick=tick_ok, **Steps().kwargs()) == 0
    assert capsys.readouterr().out == ""


def test_backup_and_publish_run_once_after_the_close_even_when_the_tick_fails(wrapper, capsys):
    done(wrapper, "2026-12-21")
    steps = Steps()
    assert wrapper.main(now=at(wrapper, 22, 15, 45), tick=tick_ok, **steps.kwargs()) == 0
    assert steps.calls == []  # session still open
    assert wrapper.main(now=at(wrapper, 22, 15, 50), tick=tick_failed, **steps.kwargs()) == 1
    assert steps.calls == ["backup", "publish"]
    out = capsys.readouterr().out
    assert "database is locked" in out and "AIOS backup: backup output" in out
    wrapper.main(now=at(wrapper, 22, 15, 55), tick=tick_ok, **steps.kwargs())
    assert steps.calls == ["backup", "publish"]


def test_holiday_backup_is_silent_but_a_failure_is_not(wrapper, capsys):
    done(wrapper, "2026-12-23")
    steps = Steps()
    assert wrapper.main(now=at(wrapper, 24, 15, 50), tick=tick_closed, **steps.kwargs()) == 0
    assert steps.calls == ["backup", "publish"] and capsys.readouterr().out == ""
    assert wrapper.main(now=at(wrapper, 25, 15, 50), tick=tick_closed, **Steps(backup_ok=False).kwargs()) == 1
    assert "backup for 2026-12-25 failed" in capsys.readouterr().out


def test_a_missed_close_is_caught_up_and_does_not_replace_todays_backup(wrapper):
    done(wrapper, "2026-12-18")  # Friday; the laptop was off at Monday's close
    steps = Steps()
    wrapper.main(now=at(wrapper, 21, 9, 0), tick=tick_ok, **steps.kwargs())
    assert steps.calls == []  # Monday morning: Friday is covered
    wrapper.main(now=at(wrapper, 22, 10, 20), tick=tick_ok, **steps.kwargs())
    assert steps.calls == ["backup", "publish"]
    wrapper.main(now=at(wrapper, 22, 15, 50), tick=tick_ok, **steps.kwargs())
    assert steps.calls == ["backup", "publish"] * 2


def test_failed_backup_is_retried_every_tick_but_alerts_once_a_day(wrapper):
    done(wrapper, "2026-12-21")
    steps = Steps(backup_ok=False)
    codes = [wrapper.main(now=at(wrapper, 22, 15, mm), tick=tick_ok, **steps.kwargs()) for mm in (50, 55)]
    assert codes == [1, 0]
    assert steps.calls == ["backup", "publish", "backup"]  # publishing does not wait for the backup
    assert json.loads(wrapper.STATE.read_text())["backup_done"] == "2026-12-21"


def test_failed_ranking_is_retried_hourly_until_it_succeeds(wrapper):
    done(wrapper, "2026-12-22")
    steps = Steps()
    wrapper.main(now=at(wrapper, 23, 8, 0), tick=tick_ok, **steps.kwargs())
    assert steps.calls == []  # nothing failed
    wrapper.aios_v2_rank.failed_marker("us").touch()
    wrapper.main(now=at(wrapper, 23, 8, 5), tick=tick_ok, **steps.kwargs())
    assert steps.calls == []  # not the first tick of the hour
    wrapper.main(now=at(wrapper, 23, 9, 0), tick=tick_ok, **steps.kwargs())
    assert steps.calls == ["rank us"]


def test_ranking_wrapper_leaves_a_marker_only_while_it_fails(wrapper, monkeypatch, capsys):
    rank = wrapper.aios_v2_rank
    ok = "V2 RANK market=us signal_date=2026-12-22\n  picks: \u201cA\u201d\n"
    for code, text in ((1, "V2 RANK FAILED market=us: only 0 stocks"), (0, ok)):
        monkeypatch.setattr(rank, "run_python", lambda *a, **k: rank.subprocess.CompletedProcess(a, code, text, ""))
        assert rank.run("us") == code
        assert rank.failed_marker("us").exists() == (code == 1)
    assert "V2 RANK FAILED" in capsys.readouterr().out


def test_output_with_a_curly_quote_is_read(wrapper, monkeypatch):
    rank = wrapper.aios_v2_rank
    monkeypatch.setattr(rank, "PY", sys.executable)
    monkeypatch.setattr(rank, "REPO", str(WRAPPER.parents[2]))
    assert "\u201d" in rank.run_python("-c", "print('\u201d')", timeout=30).stdout
