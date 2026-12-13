"""Dashboard/v2_data.py: per-market v2 state shown on the overview page."""
from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import patch

import pandas as pd

# v2_data only needs aios_data for a type name. The real module imports
# streamlit, which the test environment does not have, so stand in for it.
_stub = types.ModuleType("aios_data")
_stub.Snapshot = object
_dashboard = str(Path(__file__).resolve().parents[1] / "Dashboard")
with patch.object(sys, "path", [_dashboard, *sys.path]), patch.dict(sys.modules, {"aios_data": _stub}):
    from v2_data import format_short, v2_markets


def _snapshot(rows: list[dict], holidays: list[str]) -> types.SimpleNamespace:
    frame = pd.DataFrame(rows)
    return types.SimpleNamespace(table=lambda name: frame, market_holidays=holidays)


def _rows(market: str, date: str, count: int, is_rebalance: int) -> list[dict]:
    # Inserted worst rank first, so the test fails if picks are not sorted.
    return [
        {"market": market, "signal_date": date, "is_rebalance": is_rebalance,
         "symbol": f"S{rank}", "rank": rank, "score": 1.0 / rank}
        for rank in range(count, 0, -1)
    ]


def test_no_rows_gives_no_markets():
    assert v2_markets(_snapshot([], [])) == []


def test_picks_come_from_last_rebalance_and_sessions_skip_idx_holidays():
    rows = (
        _rows("us", "2026-12-01", 3, 1) + _rows("us", "2026-12-08", 3, 0)
        + _rows("idx", "2026-11-02", 2, 1) + _rows("idx", "2026-12-01", 12, 1)
        + _rows("idx", "2026-12-08", 3, 0)
    )
    idx, us = v2_markets(_snapshot(rows, ["2026-12-04"]))

    assert (idx.market, idx.rebalance_date, idx.latest_date) == ("idx", "2026-12-01", "2026-12-08")
    assert idx.picks["rank"].tolist() == list(range(1, 11))
    assert idx.sessions_since_rebalance == 4
    # IDX holidays do not apply to the US market.
    assert (us.market, us.sessions_since_rebalance) == ("us", 5)


def test_market_without_rebalance_has_no_picks():
    (only,) = v2_markets(_snapshot(_rows("us", "2026-12-08", 3, 0), []))

    assert only.rebalance_date is None
    assert only.picks.empty
    assert only.sessions_since_rebalance is None
    assert only.latest_date == "2026-12-08"


def test_format_short_handles_missing_values():
    assert format_short(None) == "—"
    assert format_short(pd.NaT) == "—"
    assert format_short(pd.Timestamp("2026-11-24 16:39")) == "24 Nov 16:39"
