"""Runs the v2 ranking for one market and stores it.

``python main.py v2 rank --market idx|us`` calls :meth:`V2RankingService.run`.
It fetches about five years of daily prices, keeps only sessions completed
before ``as_of`` (a bar dated ``as_of`` or later is a live quote), ranks the
universe with :func:`Business.factor_model.rank_universe`, and stores the
whole ranking.

Rebalance rule (pre-registered): the first stored ranking of a market is a
rebalance; afterwards a signal date is a rebalance when at least ``HOLD``
completed sessions have passed since the previous rebalance signal date.
Only rebalance dates produce picks (``picked = 1``) and a notification.
Re-running for a signal date that is already stored changes nothing.

Two guards protect the registered test: a ranking that covers far fewer
stocks than the previous one is refused (Yahoo sometimes serves a half-filled
last session), and so is a signal date older than the newest stored one.

Every run also stores the prices of rebalances whose holding period has ended
(``v2_outcomes``), so that later changes at Yahoo cannot alter their result.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

from Business.factor_model import (
    HOLD,
    MIN_HISTORY,
    MODEL_VERSION,
    TOP_K,
    Market,
    history_window,
    holding_window,
    rank_universe,
    tradable,
    yahoo_panel,
)
from Repository.persistence.v2_ranking_repository import V2RankingRepository

PanelFetcher = Callable[[Market, date, date], tuple[pd.DataFrame, pd.DataFrame]]
#: Refuse to rank when fewer stocks than this have a full year of history.
MIN_RANKED = 20
#: ... or fewer than this share of the previous ranking. On 2026-12-24 Yahoo
#: served 94 of 99 US stocks while it was still filling the last session.
MIN_COVERAGE = 0.95


@dataclass(frozen=True)
class V2RunResult:
    market: str
    signal_date: str
    ranked: int
    is_rebalance: bool
    picks: list[str]
    top: list[tuple[str, float]]
    already_stored: bool
    sessions_since_rebalance: int | None
    #: Top-10 stocks without a single trade in the last 20 sessions.
    untraded: tuple[str, ...] = ()


class V2RankingService:
    def __init__(self, repository: V2RankingRepository, fetch: PanelFetcher | None = None,
                 hold: int = HOLD, top_k: int = TOP_K) -> None:
        self._repo = repository
        self._fetch = fetch  # None: Yahoo, resolved at call time
        self._hold = hold
        self._top_k = top_k

    def run(self, market: Market, as_of: date, now: datetime) -> V2RunResult:
        start, end = history_window(as_of)
        fetch = self._fetch or yahoo_panel
        close, volume = fetch(market, start, end)
        if close.empty:
            raise RuntimeError(f"no prices returned for market {market.name}")
        # A bar dated today (market time) is a live quote, whatever --as-of says.
        keep = close.index.date < min(as_of, now.astimezone(ZoneInfo(market.timezone)).date())
        close, volume = close[keep], volume.reindex(close.index)[keep]
        if len(close.index) <= MIN_HISTORY:
            raise RuntimeError(f"only {len(close.index)} completed sessions; need more than {MIN_HISTORY}")

        if self._repo.outcomes_table_exists():
            self._record_outcomes(market, close, volume, now)

        ranking = rank_universe(market, close, volume, self._hold)
        if len(ranking.scores) < MIN_RANKED:
            raise RuntimeError(f"only {len(ranking.scores)} stocks have a full year of history")
        signal_date = ranking.signal_date.isoformat()
        top = [(s, float(v)) for s, v in ranking.scores.head(10).items()]
        trades = tradable(volume, ranking.signal_date)
        untraded = tuple(s for s, _ in top if not trades[s])

        existing = self._repo.get_ranking(market.name, signal_date)
        if existing:
            rebalance = existing[0].is_rebalance
            return V2RunResult(market.name, signal_date, len(existing), rebalance,
                               self._repo.picks_on(market.name, signal_date), top, True, None, untraded)

        latest = self._repo.latest_signal_date(market.name)
        if latest is not None:
            if signal_date < latest:
                raise RuntimeError(f"signal date {signal_date} is older than the stored {latest}; not backfilled")
            expected = len(self._repo.get_ranking(market.name, latest))
            if len(ranking.scores) < MIN_COVERAGE * expected:
                raise RuntimeError(
                    f"only {len(ranking.scores)} stocks have complete prices, {expected} on {latest}; try again later")

        previous = self._repo.last_rebalance_date(market.name, before=signal_date)
        if previous is None:
            sessions, rebalance = None, True
        else:
            sessions = int((close.index.date > date.fromisoformat(previous)).sum())
            rebalance = sessions >= self._hold
        picks = ranking.picks(self._top_k) if rebalance else []

        self._repo.save_ranking(
            market=market.name,
            signal_date=signal_date,
            scores=[(s, float(v)) for s, v in ranking.scores.items()],
            picks=picks,
            is_rebalance=rebalance,
            model_version=MODEL_VERSION,
            weights=ranking.weights,
            created_at=now.isoformat(),
        )
        return V2RunResult(market.name, signal_date, len(ranking.scores), rebalance, picks, top, False, sessions,
                           untraded)

    def _record_outcomes(self, market: Market, close: pd.DataFrame, volume: pd.DataFrame, now: datetime) -> None:
        for signal_date in self._repo.rebalances_without_outcome(market.name):
            symbols = [row.symbol for row in self._repo.get_ranking(market.name, signal_date)]
            window = holding_window(close, volume, date.fromisoformat(signal_date), symbols, self._hold)
            complete = window.prices[["entry_close", "exit_close"]].notna().all(axis=1).mean()
            if window.exit_date is not None and complete >= MIN_COVERAGE:
                self._repo.save_outcomes(market.name, signal_date, window, now.isoformat())
