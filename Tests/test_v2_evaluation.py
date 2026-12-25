"""Offline tests for Evaluation/v2_evaluation.py (registered v2/v3 outcome rules)."""
from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd
import pytest

from Business.factor_model import IDX, holding_window
from Evaluation import v2_evaluation as ev


def _close(days: int = 40) -> pd.DataFrame:
    index = pd.bdate_range("2026-12-01", periods=days)
    data = {f"S{i:02d}": [100.0 * (1 + 0.001 * i) ** k for k in range(days)] for i in range(12)}
    return pd.DataFrame(data, index=index)


def _rows(signal_date: str, n: int = 12) -> pd.DataFrame:
    # Rank 1 = S11 (fastest riser) ... rank 12 = S00.
    return pd.DataFrame({"market": "idx", "signal_date": signal_date,
                         "symbol": [f"S{i:02d}" for i in range(n - 1, -1, -1)], "rank": range(1, n + 1)})


def _score(rows: pd.DataFrame, close: pd.DataFrame, today: date) -> pd.DataFrame:
    done = close[close.index.date < today]
    windows = {d: holding_window(done, done, date.fromisoformat(d), list(day["symbol"]))
               for d, day in rows.groupby("signal_date")}
    return ev.score_market(rows, windows, IDX)


def test_entry_next_session_exit_twenty_sessions_later_and_cost_on_new_picks() -> None:
    close = _close()
    scored = _score(_rows("2026-12-01"), close, date(2027, 6, 1))
    v2 = scored[scored["version"] == "v2"]
    assert len(v2) == 5 and set(v2["status"]) == {"complete"}
    first = v2.iloc[0]
    assert first["entry_date"] == close.index[1].date().isoformat()
    assert first["exit_date"] == close.index[21].date().isoformat()
    s11 = close["S11"]
    expected_ret = s11.iloc[21] / s11.iloc[1] - 1
    bench = (close.iloc[21] / close.iloc[1] - 1).mean()
    assert first["return"] == pytest.approx(expected_ret)
    assert first["excess"] == pytest.approx(expected_ret - bench)
    assert first["net_excess"] == pytest.approx(expected_ret - bench - IDX.round_trip_cost)
    assert len(scored[scored["version"] == "v3"]) == 10


def test_pick_without_exit_or_with_exit_today_is_pending() -> None:
    close = _close(25)
    scored = _score(_rows("2026-12-01"), close, close.index[21].date())
    assert set(scored["status"]) == {"pending"}  # the exit bar is dated today


def test_repeat_picks_pay_no_cost() -> None:
    close = _close(60)
    rows = pd.concat([_rows("2026-12-01"), _rows(close.index[20].date().isoformat())])
    scored = _score(rows, close, date(2027, 6, 1))
    second = scored[(scored["version"] == "v2") & (scored["signal_date"] != "2026-12-01")]
    assert (second["net_excess"] == second["excess"]).all()


def _done(dates: list[str], net: float) -> pd.DataFrame:
    return pd.DataFrame({"status": "complete", "signal_date": dates, "excess": net, "net_excess": net})


def test_verdict_needs_thirty_completed_picks() -> None:
    assert ev._summary(_done(["2026-12-01"] * 29, 0.01))["verdict"] == ev.INSUFFICIENT
    assert ev._summary(_done(["2026-12-01"] * 30, 0.01))["verdict"] == "PASS"
    assert ev._summary(_done(["2026-12-01"] * 30, -0.01))["verdict"] == "FAIL"


def test_final_verdict_is_frozen_at_the_rebalance_reaching_thirty() -> None:
    # 10 picks per rebalance: the third rebalance brings the total to 30.
    base = ["2026-12-01"] * 10 + ["2027-01-01"] * 10 + ["2027-02-01"] * 10
    first = ev._summary(_done(base, 0.01))
    assert first["verdict"] == "PASS" and first["final"]["signal_date"] == "2027-02-01"
    # A newer, terrible rebalance changes the running numbers, not the verdict.
    later = pd.concat([_done(base, 0.01), _done(["2027-03-01"] * 10 * 5, -0.5)], ignore_index=True)
    after = ev._summary(later)
    assert after["verdict"] == "PASS" and after["final"] == first["final"]
    assert after["mean_net"] < 0 < first["mean_net"]
    # Same for FAIL: later good picks do not rescue it.
    failed = ev._summary(pd.concat([_done(base, -0.01), _done(["2027-03-01"] * 50, 0.5)], ignore_index=True))
    assert failed["verdict"] == "FAIL"


def test_cohort_includes_the_whole_rebalance_that_crosses_thirty() -> None:
    dates = ["2026-12-01"] * 25 + ["2027-01-01"] * 10  # 35 picks reach 30 on the second rebalance
    out = ev._summary(_done(dates, 0.01))
    assert out["final"]["completed"] == 35


def test_evaluate_reports_each_market_and_version() -> None:
    close = _close()
    report = ev.evaluate(_rows("2026-12-01"), fetch=lambda m, s, e, syms: (close, close), today=date(2027, 6, 1))
    idx = report["markets"]["idx"]
    assert idx["v2"]["completed"] == 5 and idx["v3"]["completed"] == 10
    assert idx["rebalances"] == 1 and len(report["picks"]) == 15


def test_missing_table_gives_an_empty_report(tmp_path) -> None:
    import sqlite3

    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    assert ev.evaluate(ev.load_rebalances(db))["markets"] == {}


def _fetch(close, volume=None):
    return lambda market, start, end, symbols: (close, close if volume is None else volume)


def test_recorded_outcome_survives_a_stock_that_yahoo_drops(tmp_path) -> None:
    close = _close()
    rows = _rows("2026-12-01")
    recorded = {("idx", "2026-12-01"): holding_window(close, close, date(2026, 12, 1), list(rows["symbol"]))}
    today = date(2027, 6, 1)
    before = ev.evaluate(rows, _fetch(close), today, recorded)
    gone = close.drop(columns=["S11"])  # the best pick is delisted later
    after = ev.evaluate(rows, _fetch(gone), today, recorded)
    assert after["markets"] == before["markets"] and after["strength"] == before["strength"]
    without = ev.evaluate(rows, _fetch(gone), today)
    assert without["markets"]["idx"]["v2"]["completed"] == 4  # what used to happen


def test_evaluation_uses_the_markets_own_date(monkeypatch) -> None:
    seen = {}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # 02:00 WIB on 24 Dec is still 23 Dec in New York
            return datetime(2026, 12, 23, 19, 0, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(ev, "datetime", Clock)

    def fetch(market, start, end, symbols):
        seen[market.name] = end
        return _close(), _close()

    rows = pd.concat([_rows("2026-12-01"), _rows("2026-12-01").assign(market="us")])
    ev.evaluate(rows, fetch)
    assert seen == {"idx": date(2026, 12, 25), "us": date(2026, 12, 24)}


def _strength(volume=None, close=None, signal="2026-12-23"):
    close = _close(60) if close is None else close
    rows = _rows(signal)
    volume = close if volume is None else volume
    window = holding_window(close, volume, date.fromisoformat(signal), list(rows["symbol"]))
    return ev.strength_values(rows, {signal: window}, IDX, 5), window


def test_strength_is_one_number_per_rebalance() -> None:
    values, window = _strength()
    returns = window.prices["exit_close"] / window.prices["entry_close"] - 1
    top5 = [f"S{i:02d}" for i in range(11, 6, -1)]
    assert values == [pytest.approx(returns[top5].mean() - returns.mean() - IDX.round_trip_cost)]
    assert _strength(signal="2026-12-22")[0] == []  # signals before the registration do not count


def test_strength_skips_a_stock_that_no_longer_trades() -> None:
    close = _close(60)
    volume = close.copy()
    volume["S11"] = 0.0  # suspended: ranked first, cannot be bought
    values, window = _strength(volume)
    returns = (window.prices["exit_close"] / window.prices["entry_close"] - 1).drop("S11")
    top5 = [f"S{i:02d}" for i in range(10, 5, -1)]
    assert values == [pytest.approx(returns[top5].mean() - returns.mean() - IDX.round_trip_cost)]


def test_strength_counts_a_pick_that_stops_trading_during_the_hold() -> None:
    close = _close(60)
    entry = close.index.get_loc(pd.Timestamp("2026-12-24"))
    crashed = close.copy()
    crashed.iloc[entry + 1, 11] = crashed.iloc[entry, 11] * 0.5
    crashed.iloc[entry + 2:, 11] = float("nan")  # halted after losing half
    assert _strength(close, crashed)[0][0] < _strength(close, close)[0][0] - 0.08


@pytest.mark.parametrize("idx, us, verdict", [
    ([0.02, 0.01] * 6, [0.01, 0.0] * 6, "PASS"),
    ([0.05, -0.05] * 6, [0.05, -0.05] * 6, "FAIL"),  # mean 0
    ([0.02, 0.01] * 6, [0.01] * 11, "DATA_TIDAK_CUKUP"),  # US one short
])
def test_strength_verdict(idx, us, verdict) -> None:
    out = ev.strength_verdict({"idx": idx, "us": us})
    assert out["verdict"] == verdict
    if verdict != "DATA_TIDAK_CUKUP":  # later rebalances change nothing
        assert ev.strength_verdict({"idx": idx + [-0.9], "us": us + [0.9]}) == {
            **out, "rebalances": {"idx": len(idx) + 1, "us": len(us) + 1}}


def test_strength_needs_both_markets() -> None:
    assert ev.strength_verdict({"idx": [0.02, 0.01] * 6})["verdict"] == ev.INSUFFICIENT
