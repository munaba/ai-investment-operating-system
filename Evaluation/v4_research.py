"""v4 test: candidates, measure and pass rule fixed in Docs/V4_RESEARCH.md
before this was run. No candidate passed.

    python Evaluation/v4_research.py --idx-csv DIR            # Dataset-Saham-IDX, folder Saham/Semua
    python Evaluation/v4_research.py --sec-json DIR           # <SYMBOL>_<Concept>.json from data.sec.gov

Exploratory: nothing here changes live signals. The input files stay outside
the repository (the IDX data belongs to BEI and is licensed CC BY-NC).
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

if __package__ in (None, ""):  # run as a script: make the repo importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Business.factor_model import HOLD, IDX, US
from Evaluation.v3_research import US_VALIDATION, fetch

TOP_K = 10
BUFFER = 20
#: name -> (extra factors, rank up to which a held stock stays)
CANDIDATES = {
    "idx": {"I1": (("flow20",), None), "I2": ((), BUFFER), "I3": (("flow20",), BUFFER)},
    "us": {"U1": (("roa",), None), "U2": (("sue",), None), "U3": (("roa", "sue"), None), "U4": ((), BUFFER)},
}

# ------------------------------------------------------------------ data ----


def idx_panels(csv_dir: Path) -> dict[str, pd.DataFrame]:
    """Trend, foreign flow and the daily top-100 group. Row t is known at the close of day t."""
    columns = ["date", "previous", "close", "volume", "value", "foreign_sell", "foreign_buy"]

    def read(path: Path) -> pd.DataFrame:
        return pd.read_csv(path, usecols=columns, parse_dates=["date"]).assign(symbol=path.stem)

    with ThreadPoolExecutor(8) as pool:
        rows = pd.concat(pool.map(read, sorted(csv_dir.glob("*.csv"))), ignore_index=True)
    raw = {c: rows.pivot(index="date", columns="symbol", values=c) for c in columns[1:]}
    # The source has false sessions: Saturday 2021-05-22 and Sunday 2024-01-07.
    listed = raw["close"].notna().sum(axis=1)
    real = (listed > 0.5 * listed.rolling(11, center=True, min_periods=1).median()) & (listed.index.dayofweek < 5)
    raw = {name: frame[real] for name, frame in raw.items()}

    close, volume = raw["close"].where(raw["close"] > 0), raw["volume"]
    # "previous" is adjusted for splits and rights, so close / previous chains into one price series.
    returns = (close / raw["previous"].where(raw["previous"] > 0) - 1).clip(-0.6, 0.6)
    price = (1 + returns.fillna(0)).cumprod().where(close.notna())
    active = (volume > 0).rolling(60).sum() >= 55
    seasoned = close.notna().rolling(252).sum() >= 252
    traded_value = raw["value"].fillna(0).rolling(60).median().where(active & seasoned)
    buy, sell = raw["foreign_buy"].fillna(0), raw["foreign_sell"].fillna(0)
    enough = (buy + sell > 0).rolling(HOLD).sum() >= 0.8 * HOLD
    return {
        "price": price,
        "group": traded_value.rank(axis=1, ascending=False) <= 100,
        "trend": price / price.rolling(200).mean() - 1,
        "flow20": ((buy - sell).rolling(HOLD).sum() / volume.rolling(HOLD).sum()).where(enough),
    }


def _facts(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["start", "end", "val", "filed"])
    units = json.loads(path.read_text(encoding="utf-8"))["units"]
    facts = pd.DataFrame(units.get("USD", next(iter(units.values()))))
    facts = facts[facts["form"].isin(["10-Q", "10-K", "10-Q/A", "10-K/A", "10-KT", "8-K"])]
    dates = {c: pd.to_datetime(facts[c]) for c in ("start", "end", "filed") if c in facts}
    return facts.assign(**dates).sort_values("filed")


def quarterly_income(path: Path) -> pd.DataFrame:
    """Single quarters as first filed: end, val, filed. The fourth quarter is the
    year minus the other three and is known when the annual report is filed."""
    facts = _facts(path)
    if facts.empty:
        return pd.DataFrame(columns=["end", "val", "filed"])
    facts = facts.drop_duplicates(["start", "end"], keep="first")
    days = (facts["end"] - facts["start"]).dt.days
    quarters = facts[days.between(80, 100)].drop_duplicates("end", keep="first")[["end", "val", "filed"]]
    known = quarters.set_index("end")
    rows = quarters.to_dict("records")
    for year in facts[days.between(350, 380)].drop_duplicates("end", keep="first").itertuples():
        part = known[(known.index > year.start) & (known.index < year.end)]
        if year.end not in known.index and len(part) == 3:
            rows.append({"end": year.end, "val": year.val - part["val"].sum(),
                         "filed": max(year.filed, part["filed"].max())})
    return pd.DataFrame(rows, columns=["end", "val", "filed"]).sort_values("end").reset_index(drop=True)


def us_fundamentals(income: pd.DataFrame, assets: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """``roa`` and ``sue`` per session, usable from the session after the filing date."""
    out = pd.DataFrame(np.nan, index=sessions, columns=["roa", "sue"])

    def year_ago(i: int) -> float:
        gap = (income["end"][:i] - (income["end"][i] - pd.Timedelta(365, "D"))).abs()
        match = income["val"][:i][gap <= pd.Timedelta(20, "D")]
        return float(match.iloc[0]) if len(match) else np.nan

    change = np.array([income["val"][i] - year_ago(i) for i in range(len(income))], dtype=float)
    for i in range(8, len(income)):
        year = income.iloc[i - 3 : i + 1]
        if (year["end"].iloc[-1] - year["end"].iloc[0]).days > 300:  # a quarter is missing
            continue
        filed = income["filed"][max(0, i - 7) : i + 1].max()
        later = sessions[sessions > filed]
        if later.empty:
            continue
        past = change[max(0, i - 7) : i]
        past = past[~np.isnan(past)]
        if not np.isnan(change[i]) and len(past) >= 4 and past.std(ddof=1) > 0:
            out.loc[later[0], "sue"] = np.clip(change[i] / past.std(ddof=1), -10, 10)
        balance = assets[(assets["end"] == income["end"][i]) & (assets["filed"] <= filed)]
        if len(balance) and balance["val"].iloc[0] > 0:
            out.loc[later[0], "roa"] = year["val"].sum() / balance["val"].iloc[0]
    return out.ffill(limit=130)  # about six months; older numbers are dropped


def us_panels(sec_dir: Path, symbols: tuple[str, ...]) -> dict[str, pd.DataFrame]:
    close, _ = fetch(US, symbols)
    factors = {
        s: us_fundamentals(quarterly_income(sec_dir / f"{s}_NetIncomeLoss.json"),
                           _facts(sec_dir / f"{s}_Assets.json").drop_duplicates("end", keep="first"), close.index)
        for s in close.columns
    }
    return {
        "price": close,
        "group": close.notna().rolling(252).sum() >= 252,
        "trend": close / close.rolling(200).mean() - 1,
        **{name: pd.DataFrame({s: f[name] for s, f in factors.items()}) for name in ("roa", "sue")},
    }


# -------------------------------------------------------------- backtest ----


def combined_score(trend: np.ndarray, extras: list[np.ndarray], group: np.ndarray) -> np.ndarray:
    """Mean of the percentile ranks inside the group; a missing extra counts as the middle."""
    def ranks(values: np.ndarray) -> np.ndarray:
        return pd.DataFrame(np.where(group, values, np.nan)).rank(axis=1, pct=True).to_numpy()

    parts = [ranks(trend)] + [np.where(np.isnan(r) & group, 0.5, r) for r in map(ranks, extras)]
    return np.mean(parts, axis=0)


def net_excess(score: np.ndarray, forward: np.ndarray, cost: float, keep: int | None, first: int,
               top_k: int = TOP_K) -> np.ndarray:
    """Net excess of the rebalance signalled on each day (NaN if none). Days
    t, t + 20, t + 40 ... share their previous picks: they are one start day."""
    out = np.full(len(score), np.nan)
    usable = ~np.isnan(score) & ~np.isnan(forward)
    for start in range(first, first + HOLD):
        held = np.zeros(score.shape[1], bool)
        for t in range(start, len(score), HOLD):
            ok = usable[t]
            if ok.sum() < 3 * top_k:
                held[:] = False
                continue
            order = np.argsort(-np.where(ok, score[t], -np.inf), kind="stable")
            picks = np.zeros_like(held)
            if keep:
                stay = order[:keep]
                picks[stay[held[stay]]] = True
            fill = order[~picks[order]][: top_k - picks.sum()]
            picks[fill] = True
            new = (picks & ~held).sum() / top_k
            held = picks
            out[t] = forward[t][picks].mean() - forward[t][ok].mean() - new * cost
    return out


def newey_west_t(values: np.ndarray, lag: int = HOLD) -> float:
    """t of the mean of a daily series whose neighbours share up to ``lag`` days."""
    x = values[~np.isnan(values)]
    e = x - x.mean()
    variance = e @ e / len(x)
    for i in range(1, lag + 1):
        variance += 2 * (1 - i / (lag + 1)) * (e[i:] @ e[:-i]) / len(x)
    return float(x.mean() / np.sqrt(variance / len(x)))


def evaluate(panels: dict[str, pd.DataFrame], market: str, cost: float, placebos: int = 400) -> dict[str, dict]:
    ever = panels["group"].any().to_numpy()
    p = {name: frame.loc[:, ever].to_numpy() for name, frame in panels.items()}
    group = p["group"].astype(bool) & ~np.isnan(p["trend"])
    size = group.sum(axis=1)
    first = int(np.argmax(size >= 0.9 * size.max()))
    price = p["price"]
    forward = np.full_like(price, np.nan)
    forward[: -(HOLD + 1)] = price[HOLD + 1 :] / price[1:-HOLD] - 1

    def run(extras: list[np.ndarray], keep: int | None) -> np.ndarray:
        return net_excess(combined_score(p["trend"], extras, group), forward, cost, keep, first)

    base = run([], None)
    days = np.flatnonzero(~np.isnan(base))
    middle = days[len(days) // 2]
    out = {"Base": {"net": float(np.nanmean(base)), "t": newey_west_t(base)}}
    for name, (factors, keep) in CANDIDATES[market].items():
        extras = [p[f] for f in factors]
        net = run(extras, keep)
        gain = net - base
        starts = pd.Series(gain).groupby(np.arange(len(gain)) % HOLD).mean()
        row = {"net": float(np.nanmean(net)), "gain": float(np.nanmean(gain)), "t": newey_west_t(gain),
               "halves": (float(np.nanmean(gain[:middle])), float(np.nanmean(gain[middle:]))),
               "starts_better": float((starts > 0).mean()), "placebos_beaten": None}
        if factors and placebos:
            shuffled = [np.random.default_rng(i).permutation(price.shape[1]) for i in range(placebos)]
            fake = [np.nanmean(run([x[:, order] for x in extras], keep)) for order in shuffled]
            row["placebos_beaten"] = float(np.mean(row["net"] > np.array(fake)))
        row["passes"] = (min(row["halves"]) > 0 and row["starts_better"] >= 0.85 and row["t"] >= 2.0
                         and (row["placebos_beaten"] is None or row["placebos_beaten"] >= 0.95))
        out[name] = row
    return out


def _print(title: str, results: dict[str, dict]) -> None:
    print(f"\n=== {title}\n{'':6}{'net':>8}{'gain':>8}{'t':>7}{'1st half':>10}{'2nd half':>10}{'starts':>8}{'placebo':>9}")
    for name, r in results.items():
        line = f"{name:6}{r['net']:>+8.2%}"
        if "gain" in r:
            placebo = "" if r["placebos_beaten"] is None else f"{r['placebos_beaten']:.0%}"
            line += (f"{r['gain']:>+8.2%}{r['t']:>7.2f}{r['halves'][0]:>+10.2%}{r['halves'][1]:>+10.2%}"
                     f"{r['starts_better']:>8.0%}{placebo:>9}  {'PASS' if r['passes'] else ''}")
        print(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--idx-csv", type=Path)
    parser.add_argument("--sec-json", type=Path)
    parser.add_argument("--placebos", type=int, default=400)
    args = parser.parse_args()
    if not (args.idx_csv or args.sec_json):
        parser.error("give --idx-csv, --sec-json or both")
    if args.idx_csv:
        _print("IDX, daily top 100", evaluate(idx_panels(args.idx_csv), "idx", IDX.round_trip_cost, args.placebos))
    if args.sec_json:
        for title, symbols in (("US, v2 list", US.universe), ("US, v3 validation list", US_VALIDATION)):
            _print(title, evaluate(us_panels(args.sec_json, symbols), "us", US.round_trip_cost, args.placebos))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
