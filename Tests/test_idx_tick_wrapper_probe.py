"""Yahoo probe handling in ops/hermes/aios_idx_tick.py main().

The wrapper re-probes once before skipping a tick as provider_down and
alerts (rc=1) only on the first skip of the day. Neither path had a test.
"""
import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

WRAPPER = Path(__file__).resolve().parents[1] / "ops" / "hermes" / "aios_idx_tick.py"
NO_JOB_OUT = "IDX SCHEDULER TICK 2026-12-08\n  (no job considered this tick)\n"


@pytest.fixture
def wrapper(tmp_path, monkeypatch):
    monkeypatch.setenv("AIOS_WRAPPER_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("aios_idx_tick_under_test", WRAPPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.STATE_DIR == tmp_path  # never touch the live state dir
    return mod


def probes(*results):
    seq = iter(results)
    calls = []

    def probe():
        calls.append(1)
        return next(seq)

    return probe, calls


def in_window(mod, hh=10, mm=0):
    return datetime(2026, 12, 8, hh, mm, tzinfo=mod.WIB)


def test_recovered_reprobe_runs_tick(wrapper):
    probe, calls = probes(False, True)
    ticks, waits = [], []

    def tick():
        ticks.append(1)
        return 0, NO_JOB_OUT, ""

    rc = wrapper.main(now=in_window(wrapper), probe=probe, tick=tick, wait=waits.append)

    assert rc == 0
    assert len(calls) == 2 and waits == [wrapper.PROBE_RETRY_WAIT]
    assert ticks == [1]
    assert "provider_down" not in wrapper.LOG.read_text(encoding="utf-8")


def test_both_probes_down_skips_and_alerts_once_per_day(wrapper):
    def no_tick():
        raise AssertionError("tick must not run while Yahoo is down")

    first = wrapper.main(now=in_window(wrapper), probe=probes(False, False)[0], tick=no_tick, wait=lambda s: None)
    second = wrapper.main(now=in_window(wrapper, 10, 5), probe=probes(False, False)[0], tick=no_tick, wait=lambda s: None)

    assert (first, second) == (1, 0)
    assert wrapper.LOG.read_text(encoding="utf-8").count("SKIPPED provider_down") == 2


def test_outside_fetch_window_does_not_probe(wrapper):
    probe, calls = probes()
    rc = wrapper.main(now=in_window(wrapper, 20, 0), probe=probe,
                      tick=lambda: (0, NO_JOB_OUT, ""), wait=lambda s: None)
    assert rc == 0 and calls == []
