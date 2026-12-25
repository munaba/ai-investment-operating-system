"""PortfolioAnalysisSkill: orders analysed stocks by recommendation, then by confidence.

An unknown recommendation counts as SELL and an unknown confidence as LOW, so a stock whose
analysis failed shows up here as SELL/LOW. ``WatchlistAnalysisSkill`` keeps the failure status
instead, and that is the list ``RankingEngine`` uses.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from Orchestration.base_skill import BaseSkill
from Orchestration.skill_result import SkillResult


class PortfolioAnalysisSkill(BaseSkill):
    """BUY, WAIT, SELL, and within those HIGH, MEDIUM, LOW. Equal stocks keep their input order."""

    @property
    def name(self) -> str:
        return "portfolio_analysis"

    @property
    def description(self) -> str:
        return "Rank multiple analyzed stocks by recommendation and confidence."

    def execute(self, context: Any) -> SkillResult:
        """Rank the list in ``context.parameters["stocks"]``. Rank 1 is the best."""
        stocks = []
        parameters = getattr(context, "parameters", None)
        if isinstance(parameters, Mapping):
            raw_stocks = parameters.get("stocks")
            if isinstance(raw_stocks, list):
                stocks = raw_stocks

        normalized = []
        for stock in stocks:
            symbol = None
            recommendation = None
            confidence = None
            if isinstance(stock, dict):
                symbol = stock.get("symbol")
                analysis = stock.get("analysis")
                if isinstance(analysis, dict):
                    recommendation = analysis.get("recommendation")
                    confidence = analysis.get("confidence")

            if recommendation not in ("BUY", "WAIT", "SELL"):
                recommendation = "SELL"
            if confidence not in ("HIGH", "MEDIUM", "LOW"):
                confidence = "LOW"

            normalized.append((symbol, recommendation, confidence))

        recommendation_priority = {"BUY": 0, "WAIT": 1, "SELL": 2}
        confidence_priority = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}

        ordered = sorted(
            normalized,
            key=lambda entry: (
                recommendation_priority[entry[1]],
                confidence_priority[entry[2]],
            ),
        )

        ranking = []
        for position, (symbol, recommendation, confidence) in enumerate(ordered, start=1):
            ranking.append({
                "rank": position,
                "symbol": symbol,
                "recommendation": recommendation,
                "confidence": confidence,
            })

        return SkillResult(
            success=True,
            output={"ranking": ranking},
            error=None,
            metadata={},
        )