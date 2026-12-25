"""WatchlistAnalysisSkill: orders analysed stocks by how much attention they deserve.

A stock without a real BUY, WAIT or SELL must never turn into a SELL. It keeps its failure
status (``DATA_ERROR``, ``ANALYSIS_FAILED``, ``INSUFFICIENT_DATA`` or ``SKIPPED``) in the
``recommendation`` field, without a confidence. ``RankingEngine`` leaves such a stock out and
reports the status as the reason.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from Orchestration.base_skill import BaseSkill
from Orchestration.skill_result import SkillResult


class WatchlistAnalysisSkill(BaseSkill):
    """One fixed priority table. Stocks with the same priority keep their input order."""

    @property
    def name(self) -> str:
        return "watchlist_analysis"

    @property
    def description(self) -> str:
        return "Prioritize watchlist candidates by recommendation and confidence."

    def execute(self, context: Any) -> SkillResult:
        """Order the list in ``context.parameters["stocks"]``. Priority 1 comes first."""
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
            summary = None
            status = None
            analysis = None
            if isinstance(stock, dict):
                symbol = stock.get("symbol")
                status = stock.get("status")
                analysis = stock.get("analysis")
                if isinstance(analysis, dict):
                    recommendation = analysis.get("recommendation")
                    confidence = analysis.get("confidence")
                    summary = analysis.get("summary")

            if not isinstance(analysis, dict):
                # No analysis, so no signal: pass on the status from MarketAnalysisSkill.
                if status in ("DATA_ERROR", "ANALYSIS_FAILED", "INSUFFICIENT_DATA", "SKIPPED"):
                    recommendation = status
                else:
                    recommendation = "SKIPPED"
                confidence = None
            elif recommendation not in ("BUY", "WAIT", "SELL"):
                # An analysis without a real recommendation (None or UNKNOWN) is treated the same.
                if status in ("DATA_ERROR", "ANALYSIS_FAILED", "INSUFFICIENT_DATA", "SKIPPED"):
                    recommendation = status
                else:
                    recommendation = "SKIPPED"
                confidence = None
            # A real recommendation with an unknown confidence counts as LOW.
            if (
                recommendation in ("BUY", "WAIT", "SELL")
                and confidence not in ("HIGH", "MEDIUM", "LOW")
                and isinstance(analysis, dict)
            ):
                confidence = "LOW"

            normalized.append((symbol, recommendation, confidence, summary))

        priority_table = {
            ("BUY", "HIGH"): 1,
            ("BUY", "MEDIUM"): 2,
            ("BUY", "LOW"): 3,
            ("WAIT", "HIGH"): 4,
            ("WAIT", "MEDIUM"): 5,
            ("WAIT", "LOW"): 6,
            ("SELL", "HIGH"): 7,
            ("SELL", "MEDIUM"): 8,
            ("SELL", "LOW"): 9,
        }

        ordered = sorted(
            normalized,
            # A failure status is not in the table, so it goes last.
            key=lambda entry: priority_table.get((entry[1], entry[2]), 99),
        )

        watchlist = []
        for position, (symbol, recommendation, confidence, summary) in enumerate(ordered, start=1):
            watchlist.append({
                "priority": position,
                "symbol": symbol,
                "recommendation": recommendation,
                "confidence": confidence,
                "summary": summary,
            })

        return SkillResult(
            success=True,
            output={"watchlist": watchlist},
            error=None,
            metadata={},
        )