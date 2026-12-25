"""MarketAnalysisSkill: runs ``TextAnalysisSkill`` for each symbol and collects the results.

A symbol that fails never stops the others. Every symbol stays in ``stocks``, in input order,
so the ranking step can report the failure.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from Orchestration.base_skill import BaseSkill
from Orchestration.skill_context import SkillContext
from Orchestration.skill_result import SkillResult
from Orchestration.text_analysis_skill import TextAnalysisSkill


class MarketAnalysisSkill(BaseSkill):
    """Runs one ``TextAnalysisSkill`` per symbol."""

    @property
    def name(self) -> str:
        return "market_analysis"

    @property
    def description(self) -> str:
        return "Analyze multiple stocks by running TextAnalysisSkill for each symbol."

    def execute(self, context: Any) -> SkillResult:
        """Analyse the list in ``context.parameters["symbols"]``; no list counts as no symbols.

        Each stock has a ``status``: ``SUCCESS``, ``DATA_ERROR`` or ``INSUFFICIENT_DATA`` from the
        analysis, or ``ANALYSIS_FAILED`` (and ``analysis`` None) when the analysis raised.
        ``success`` is False if any symbol had a Tool failure or raised; ``INSUFFICIENT_DATA`` alone
        does not count. ``error`` lists the failed symbols.
        """
        symbols = []
        parameters = getattr(context, "parameters", None)
        if isinstance(parameters, Mapping):
            raw_symbols = parameters.get("symbols")
            if isinstance(raw_symbols, list):
                symbols = raw_symbols

        task = getattr(context, "task", None)
        metadata = getattr(context, "metadata", None)
        if not isinstance(metadata, Mapping):
            metadata = {}
        tool_context_factory = getattr(context, "tool_context_factory", None)

        stocks = []
        failures = []

        for symbol in symbols:
            per_symbol_context = SkillContext(
                task=task,
                parameters={"symbol": symbol},
                metadata=metadata,
                tool_context_factory=tool_context_factory,
            )

            analysis_skill = TextAnalysisSkill()
            if hasattr(self, "_resolve_tool"):
                analysis_skill._resolve_tool = self._resolve_tool

            try:
                result = analysis_skill.execute(per_symbol_context)
            except Exception as exc:  # noqa: BLE001
                # There is no analysis to take a status from.
                failures.append(f"{symbol}: {exc}")
                stocks.append(
                    {"symbol": symbol, "analysis": None, "status": "ANALYSIS_FAILED"}
                )
                continue

            if not result.success:
                failures.append(f"{symbol}: {result.error}")

            analysis = None
            price_evidence = None
            news_evidence = None
            fundamental_evidence = None
            if isinstance(result.output, dict):
                analysis = result.output.get("analysis")
                # RankingEngine scores this evidence too.
                price_evidence = result.output.get("price")
                news_evidence = result.output.get("news")
                fundamental_evidence = result.output.get("fundamental")

            # WatchlistAnalysisSkill reads the status next to the analysis, not inside it.
            status = None
            if isinstance(analysis, dict):
                status = analysis.get("status")

            stocks.append(
                {
                    "symbol": symbol,
                    "analysis": analysis,
                    "status": status,
                    "price": price_evidence,
                    "news": news_evidence,
                    "fundamental": fundamental_evidence,
                }
            )

        combined_success = not failures
        combined_error = "; ".join(failures) if failures else None

        return SkillResult(
            success=combined_success,
            output={"stocks": stocks},
            error=combined_error,
            metadata={},
        )