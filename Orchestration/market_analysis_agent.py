"""MarketAnalysisAgent: runs the three Skills of the scan in a fixed order.

``MarketAnalysisSkill`` analyses the symbols. The portfolio and the watchlist Skill then each
order the same stocks in their own way. ``RankingEngine`` reads ``market`` and ``watchlist``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from Orchestration.market_analysis_skill import MarketAnalysisSkill
from Orchestration.portfolio_analysis_skill import PortfolioAnalysisSkill
from Orchestration.skill_context import SkillContext
from Orchestration.watchlist_analysis_skill import WatchlistAnalysisSkill


class MarketAnalysisAgent:
    """Runs the three Skills and collects their results. It never picks or skips one."""

    def __init__(
        self,
        market_analysis_skill: MarketAnalysisSkill,
        portfolio_analysis_skill: PortfolioAnalysisSkill,
        watchlist_analysis_skill: WatchlistAnalysisSkill,
    ) -> None:
        """``market_analysis_skill`` must already have ``_resolve_tool``, or every symbol fails."""
        self._market_analysis_skill = market_analysis_skill
        self._portfolio_analysis_skill = portfolio_analysis_skill
        self._watchlist_analysis_skill = watchlist_analysis_skill

    def execute(self, task: Any) -> Any:
        """Analyse the list in ``task.metadata["symbols"]``; no list counts as no symbols.

        Returns the ``SkillResult`` of each Skill under ``market``, ``portfolio`` and ``watchlist``.
        """
        symbols = []
        task_metadata = getattr(task, "metadata", None)
        if isinstance(task_metadata, Mapping):
            raw_symbols = task_metadata.get("symbols")
            if isinstance(raw_symbols, list):
                symbols = raw_symbols

        market_context = SkillContext(
            task=task,
            parameters={"symbols": symbols},
            metadata={},
            tool_context_factory=None,
        )
        market_result = self._market_analysis_skill.execute(market_context)

        stocks = []
        market_output = getattr(market_result, "output", None)
        if isinstance(market_output, Mapping):
            raw_stocks = market_output.get("stocks")
            if isinstance(raw_stocks, list):
                stocks = raw_stocks

        portfolio_context = SkillContext(
            task=task,
            parameters={"stocks": stocks},
            metadata={},
            tool_context_factory=None,
        )
        portfolio_result = self._portfolio_analysis_skill.execute(portfolio_context)

        watchlist_context = SkillContext(
            task=task,
            parameters={"stocks": stocks},
            metadata={},
            tool_context_factory=None,
        )
        watchlist_result = self._watchlist_analysis_skill.execute(watchlist_context)

        return {
            "market": market_result,
            "portfolio": portfolio_result,
            "watchlist": watchlist_result,
        }