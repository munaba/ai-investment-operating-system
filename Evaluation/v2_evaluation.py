"""Evaluation of the registered v2 (top 5) and v3 (top 10) signals.

Rules: Docs/SIGNAL_EVALUATION.md, "v2 registration" and "v3 registration".
Reads ``v2_rankings`` read-only. For every rebalance signal date and every
pick:

* entry = close of the first session after the signal date,
* exit = close ``HOLD`` sessions after entry,
* excess = pick return minus the equal-weight mean return of every stock
  ranked that date (same entry and exit),
* net = excess minus the market's round-trip cost when the pick was not
  held at the previous rebalance.

A pick whose exit close does not exist yet (or is dated today, a live
quote) is pending. Verdict per market and version: fewer than 30 completed
picks -> DATA_TIDAK_CUKUP; else PASS if mean net excess > 0 and more than
50% of picks have positive net excess; else FAIL. The verdict is frozen: it
is judged on the picks up to the earliest rebalance that brings the
cumulative completed count to 30; later picks only change the running
numbers (see "2026-12-22 addendum").

Entry and exit prices come from ``v2_outcomes`` once a rebalance is recorded
there, else from Yahoo.

The ``strength`` block is the second test, registered 2026-12-25: tradable
stocks only, one number per rebalance, both markets together. It never
changes the verdicts above.

    python Evaluation/v2_evaluation.py [--db PATH]
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

if __package__ in (None, ""):  # run as a script: make the repo importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Business.factor_model import HOLD, MARKETS, HoldingWindow, Market, holding_window, yahoo_panel

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "investment_platform.db"
MIN_COMPLETED = 30
INSUFFICIENT = "DATA_TIDAK_CUKUP"
VERSIONS = {"v2": 5, "v3": 10}

STRENGTH_FROM = "2026-12-23"  # first signal date whose outcome was unknown at registration
STRENGTH_REBALANCES = 12  # per market
STRENGTH_MIN_T = 1.0

Outcomes = dict[tuple[str, str], HoldingWindow]
Fetcher = Callable[[Market, date, date, tuple[str, ...]], tuple[pd.DataFrame, pd.DataFrame]]


def load_rebalances(db_path: Path) -> pd.DataFrame:
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v2_rankings'").fetchone()
        if not exists:
            return pd.DataFrame(columns=["market", "signal_date", "symbol", "rank"])
        return pd.read_sql_query(
            "SELECT market, signal_date, symbol, rank FROM v2_rankings WHERE is_rebalance = 1 "
            "ORDER BY market, signal_date, rank",
            conn,
        )


def load_outcomes(db_path: Path) -> Outcomes:
    """Recorded entry and exit prices per (market, signal date)."""
    uri = f"file:{Path(db_path).resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v2_outcomes'").fetchone():
            return {}
        rows = pd.read_sql_query("SELECT * FROM v2_outcomes", conn)
    return {
        key: HoldingWindow(
            date.fromisoformat(g["entry_date"].iloc[0]), date.fromisoformat(g["exit_date"].iloc[0]),
            g.set_index("symbol")[["entry_close", "exit_close", "last_close"]].astype(float).assign(
                tradable=g.set_index("symbol")["tradable"].astype(bool)),
        )
        for key, g in rows.groupby(["market", "signal_date"])
    }


def _frozen_cohort(done: pd.DataFrame) -> pd.DataFrame | None:
    """Completed picks up to and including the earliest rebalance at which the
    cumulative completed count reaches MIN_COMPLETED; None before that."""
    counts = done.groupby("signal_date").size().sort_index().cumsum()
    reached = counts[counts >= MIN_COMPLETED]
    if reached.empty:
        return None
    return done[done["signal_date"] <= reached.index[0]]


def _summary(picks: pd.DataFrame) -> dict:
    """Running numbers plus a frozen verdict (Docs/SIGNAL_EVALUATION.md,
    "2026-12-22 addendum"): the verdict is judged once, on the cohort above,
    so picks completed later never change it. Derived from the data on every
    call, nothing is stored."""
    done = picks[picks["status"] == "complete"]
    n = len(done)
    out = {"completed": n, "pending": int((picks["status"] == "pending").sum())}
    if n:
        out["mean_net"] = float(done["net_excess"].mean())
        out["mean_excess"] = float(done["excess"].mean())
        out["hit_rate"] = float((done["net_excess"] > 0).mean())
    cohort = _frozen_cohort(done)
    if cohort is None:
        out["verdict"] = INSUFFICIENT
        return out
    mean_net = float(cohort["net_excess"].mean())
    hit_rate = float((cohort["net_excess"] > 0).mean())
    out["verdict"] = "PASS" if mean_net > 0 and hit_rate > 0.5 else "FAIL"
    out["final"] = {"signal_date": str(cohort["signal_date"].max()), "completed": len(cohort),
                    "mean_net": mean_net, "hit_rate": hit_rate}
    return out


def score_market(rows: pd.DataFrame, windows: dict[str, HoldingWindow], market: Market) -> pd.DataFrame:
    """One record per pick, under the registered v2/v3 rules."""
    records = []
    for version, top_k in VERSIONS.items():
        previous: set[str] = set()
        for signal_date, day in rows.groupby("signal_date", sort=True):
            picks = list(day.sort_values("rank").head(top_k)["symbol"])
            window = windows[signal_date]
            start = window.prices["entry_close"]
            returns = (window.prices["exit_close"] / start.where(start > 0) - 1).dropna()
            for symbol in picks:
                rec = {"market": market.name, "version": version, "signal_date": signal_date, "symbol": symbol,
                       "entry_date": window.entry_date.isoformat() if window.entry_date else None,
                       "exit_date": window.exit_date.isoformat() if window.exit_date else None,
                       "return": None, "excess": None, "net_excess": None, "status": "pending"}
                if symbol in returns.index:
                    ret, excess = float(returns[symbol]), float(returns[symbol] - returns.mean())
                    cost = market.round_trip_cost if symbol not in previous else 0.0
                    rec.update({"return": ret, "excess": excess, "net_excess": excess - cost, "status": "complete"})
                records.append(rec)
            previous = set(picks)
    return pd.DataFrame.from_records(records)


def strength_values(rows: pd.DataFrame, windows: dict[str, HoldingWindow], market: Market, top_k: int) -> list[float]:
    """Net excess of each finished rebalance as one number, tradable stocks only.

    A stock that stopped trading during the hold counts with its last close,
    so a pick cannot leave the sample by disappearing.
    """
    values: list[float] = []
    previous: set[str] = set()
    for signal_date, day in rows[rows["signal_date"] >= STRENGTH_FROM].groupby("signal_date", sort=True):
        window = windows[signal_date]
        if window.exit_date is None:
            break
        prices = window.prices[window.prices["tradable"] & (window.prices["entry_close"] > 0)]
        returns = prices["last_close"] / prices["entry_close"] - 1
        ranked = [s for s in day.sort_values("rank")["symbol"] if s in returns.index]
        picks = ranked[:top_k]
        new = len(set(picks) - previous) / top_k
        values.append(float(returns[picks].mean() - returns.mean() - new * market.round_trip_cost))
        previous = set(picks)
    return values


def strength_verdict(values: dict[str, list[float]]) -> dict:
    """One-sided t-test on the first ``STRENGTH_REBALANCES`` of every market."""
    out = {"rebalances": {name: len(v) for name, v in values.items()}, "verdict": INSUFFICIENT}
    sample = pd.Series([x for v in values.values() for x in v[:STRENGTH_REBALANCES]], dtype=float)
    if len(sample):
        out["mean_net"] = float(sample.mean())
    if set(values) == set(MARKETS) and all(len(v) >= STRENGTH_REBALANCES for v in values.values()):
        out["t"] = float(sample.mean() / (sample.std(ddof=1) / math.sqrt(len(sample))))
        out["verdict"] = "PASS" if out["t"] >= STRENGTH_MIN_T else "FAIL"
    return out


def evaluate(rebalances: pd.DataFrame, fetch: Fetcher | None = None, today: date | None = None,
             outcomes: Outcomes | None = None) -> dict:
    """``today`` defaults to the current date of each market, so a bar of a
    session that is still open there never counts."""
    fetch = fetch or (lambda m, s, e, syms: yahoo_panel(m, s, e, syms))
    outcomes = outcomes or {}
    result: dict = {
        "rules": {"hold_sessions": HOLD, "min_completed": MIN_COMPLETED, "versions": VERSIONS},
        "markets": {}, "picks": [],
        "strength": {"rules": {"signals_from": STRENGTH_FROM, "rebalances_per_market": STRENGTH_REBALANCES,
                               "min_t": STRENGTH_MIN_T}},
    }
    strength: dict[str, dict[str, list[float]]] = {version: {} for version in VERSIONS}
    for market_name, rows in rebalances.groupby("market"):
        market = MARKETS[market_name]
        market_today = today or datetime.now(ZoneInfo(market.timezone)).date()
        windows = {d: outcomes[market_name, d] for d in rows["signal_date"].unique() if (market_name, d) in outcomes}
        open_rows = rows[~rows["signal_date"].isin(windows)]
        if not open_rows.empty:
            # 45 days earlier: the 20 sessions that decide whether a stock trades.
            start = date.fromisoformat(open_rows["signal_date"].min()) - timedelta(days=45)
            close, volume = fetch(market, start, market_today + timedelta(days=1),
                                  tuple(sorted(open_rows["symbol"].unique())))
            keep = close.index.date < market_today  # completed sessions only
            for signal_date, day in open_rows.groupby("signal_date"):
                windows[signal_date] = holding_window(close[keep], volume[keep], date.fromisoformat(signal_date),
                                                      list(day["symbol"]))
        scored = score_market(rows, windows, market)
        result["markets"][market_name] = {
            version: _summary(scored[scored["version"] == version]) for version in VERSIONS
        }
        result["markets"][market_name]["rebalances"] = int(rows["signal_date"].nunique())
        result["picks"].extend(json.loads(scored.to_json(orient="records")))
        for version, top_k in VERSIONS.items():
            strength[version][market_name] = strength_values(rows, windows, market, top_k)
    result["strength"].update({version: strength_verdict(values) for version, values in strength.items()})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    report = evaluate(load_rebalances(args.db), outcomes=load_outcomes(args.db))
    print(json.dumps({k: report[k] for k in ("rules", "markets", "strength")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
