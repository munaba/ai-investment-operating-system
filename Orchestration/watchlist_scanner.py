"""WatchlistScanner: runs ``MarketAnalysisAgent`` once for each ticker on the watchlist."""

from __future__ import annotations

from typing import Any, Dict, List

from Orchestration.market_analysis_agent import MarketAnalysisAgent
from Orchestration.skill_result import SkillResult
from Orchestration.task import Task
from Repository.persistence.watchlist_repository import WatchlistRepository


class WatchlistScanner:
    """One agent call per ticker, so an error in one ticker cannot stop the others."""

    def __init__(
        self,
        watchlist_repository: WatchlistRepository,
        market_analysis_agent: MarketAnalysisAgent,
    ) -> None:
        self._watchlist_repository = watchlist_repository
        self._market_analysis_agent = market_analysis_agent

    def scan(self) -> Dict[str, Any]:
        """Return the result of ``MarketAnalysisAgent.execute`` for each ticker, by ticker.

        A ticker whose analysis raises gets a failed result. An error while reading the watchlist
        is not caught.
        """
        tickers: List[str] = self._watchlist_repository.list_all()

        results: Dict[str, Any] = {}
        for ticker in tickers:
            task = Task(
                name=f"watchlist_scan:{ticker}",
                description="",
                metadata={"symbols": [ticker]},
            )
            try:
                results[ticker] = self._market_analysis_agent.execute(task)
            except Exception as exc:  # noqa: BLE001 -- the other tickers must still be scanned
                results[ticker] = self._failure_result(str(exc))

        return results

    @staticmethod
    def _failure_result(error: str) -> Dict[str, SkillResult]:
        """Build a failed result with the same keys as a normal one, so the ticker is reported
        as an error instead of missing from the scan."""
        failed = SkillResult(success=False, output=None, error=error)
        return {"market": failed, "portfolio": failed, "watchlist": failed}