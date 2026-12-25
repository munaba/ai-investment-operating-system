"""Offline tests for Evaluation/v4_research.py (synthetic data, no network)."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from Evaluation import v4_research as v4


def _panels(strength: float, days: int = 1000, n: int = 90, seed: int = 1) -> dict[str, pd.DataFrame]:
    """A market in which ``flow20`` moves the next day's return by ``strength``."""
    rng = np.random.default_rng(seed)
    signal = np.zeros((days, n))
    for t in range(1, days):
        signal[t] = 0.95 * signal[t - 1] + rng.normal(size=n) * 0.31
    returns = rng.normal(0, 0.02, (days, n))
    returns[1:] += strength * signal[:-1]
    index = pd.bdate_range("2020-01-01", periods=days)
    price = pd.DataFrame(np.exp(returns.cumsum(axis=0)), index)
    group = pd.DataFrame(np.arange(days)[:, None] * np.ones(n) >= 252, index)
    return {"price": price, "group": group, "trend": price / price.rolling(200).mean() - 1,
            "flow20": pd.DataFrame(signal, index)}


def test_a_real_signal_passes_and_noise_does_not() -> None:
    assert v4.evaluate(_panels(0.002), "idx", 0.004, placebos=20)["I1"]["passes"]
    assert not v4.evaluate(_panels(0.0), "idx", 0.004, placebos=20)["I1"]["passes"]


def test_entry_is_the_next_close_and_costs_only_hit_new_names() -> None:
    days, n = 45, 30
    score = np.tile(np.arange(n, 0, -1.0), (days, 1))  # always the same ten picks
    forward = np.zeros((days, n))
    forward[:, :10] = 0.10
    net = v4.net_excess(score, forward, cost=0.01, keep=None, first=0)
    excess = 0.10 - 0.10 * 10 / n
    np.testing.assert_allclose(net[[0, 20, 40]], [excess - 0.01, excess, excess])

    # A jump on the signal day itself must not be earned.
    price = pd.DataFrame(np.ones((400, 40)), pd.bdate_range("2020-01-01", periods=400))
    price.iloc[320:, 0] = 2.0
    trend = price * 0.0
    trend.iloc[320:, 0] = 1.0  # stock 0 is ranked first from the day of the jump on
    group = pd.DataFrame(np.arange(400)[:, None] * np.ones(40) >= 252, price.index)
    base = v4.evaluate({"price": price, "group": group, "trend": trend, "flow20": trend}, "idx", 0.0, placebos=0)
    assert abs(base["I1"]["net"]) < 0.02


def test_the_buffer_keeps_a_stock_until_it_leaves_the_top_20() -> None:
    n = 40
    first, second = np.arange(n, 0, -1.0), np.arange(n, 0, -1.0)
    second[0], second[1] = 40 - 14.5, 40 - 24.5  # stock 0 falls to rank 14, stock 1 to rank 24
    score = np.vstack([first] * 20 + [second] * 20)
    forward = np.zeros((40, n))
    forward[20:, 0] = 1.0  # only stock 0 earns anything in the second period
    kept = v4.net_excess(score, forward, 0.0, 20, 0)[20]
    sold = v4.net_excess(score, forward, 0.0, None, 0)[20]
    assert kept > 0.07 and sold < 0


def _write(path, rows) -> None:
    keys = ("start", "end", "val", "filed", "form")
    path.write_text(json.dumps({"units": {"USD": [dict(zip(keys, r, strict=True)) for r in rows]}}), encoding="utf-8")


def test_the_fourth_quarter_is_known_only_when_the_annual_report_is_filed(tmp_path) -> None:
    path = tmp_path / "X_NetIncomeLoss.json"
    _write(path, [
        ("2023-01-01", "2023-03-31", 10, "2023-05-01", "10-Q"),
        ("2023-04-01", "2023-06-30", 20, "2023-08-01", "10-Q"),
        ("2023-07-01", "2023-09-30", 30, "2023-11-01", "10-Q"),
        ("2023-01-01", "2023-12-31", 100, "2024-02-15", "10-K"),
        ("2023-01-01", "2023-03-31", 99, "2024-05-01", "10-Q"),  # restated a year later: the first value counts
    ])
    quarters = v4.quarterly_income(path)
    assert quarters["val"].tolist() == [10, 20, 30, 40]
    assert quarters["filed"].iloc[-1] == pd.Timestamp("2024-02-15")


def test_a_filing_counts_from_the_next_session(tmp_path) -> None:
    ends = pd.date_range("2020-03-31", periods=12, freq="QE")
    income = pd.DataFrame({"end": ends, "val": [10, 12, 9, 14, 15, 13, 16, 18, 17, 21, 20, 40],
                           "filed": ends + pd.Timedelta(35, "D")})
    assets = pd.DataFrame({"end": ends, "val": 1000.0, "filed": income["filed"]})
    sessions = pd.bdate_range("2020-01-01", "2023-12-29")
    out = v4.us_fundamentals(income, assets, sessions)
    filed = income["filed"].iloc[-1]
    before, after = out.loc[:filed].iloc[-1], out.loc[filed + pd.Timedelta(1, "D") :].iloc[0]
    assert before["roa"] == (18 + 17 + 21 + 20) / 1000 and after["roa"] == (17 + 21 + 20 + 40) / 1000
    assert after["sue"] > before["sue"]
