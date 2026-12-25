"""RankingEngine: scores and ranks the symbols of one watchlist scan.

    score = recommendation weight * 10 + confidence weight
          + price trend + news sentiment + valuation + quality weights

A symbol whose watchlist analysis is missing, failed or malformed is left out, see
:meth:`RankingEngine.extract_failures`. Missing evidence scores 0 and drops nobody.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from Business.ranking_weights_config import RankingWeights, load_ranking_weights
from Orchestration.skill_result import SkillResult

#: Status values ``WatchlistAnalysisSkill`` writes in place of a recommendation when the analysis
#: failed. Only used to report the reason.
_FAILURE_STATUS_VALUES = ("DATA_ERROR", "ANALYSIS_FAILED", "INSUFFICIENT_DATA", "SKIPPED")


@dataclass(frozen=True)
class ScoreBreakdown:
    """How the score of one symbol was built: each value, and what it added.

    The six ``*_contribution`` fields add up to ``RankedSymbol.score``. An evidence value is
    ``None`` when the scan had none.
    """

    recommendation: str
    recommendation_weight: int
    recommendation_contribution: int
    confidence: str
    confidence_weight: int
    confidence_contribution: int
    technical_trend: Optional[str] = None
    technical_contribution: int = 0
    sentiment: Optional[str] = None
    sentiment_contribution: int = 0
    fundamental_valuation: Optional[str] = None
    fundamental_valuation_contribution: int = 0
    fundamental_quality: Optional[str] = None
    fundamental_quality_contribution: int = 0


@dataclass
class RankedSymbol:
    """One symbol after scoring. ``rank`` 1 has the highest score of the whole watchlist.

    ``priority`` comes from the watchlist analysis and has nothing to do with ``rank``.
    """

    symbol: str
    recommendation: str
    confidence: str
    priority: int
    score: int
    rank: int
    score_breakdown: Optional[ScoreBreakdown] = None


class RankingEngine:
    """Turns the result of ``WatchlistScanner.scan()`` into a ranked list."""

    def __init__(self, weights: Optional[RankingWeights] = None) -> None:
        """``weights`` default to :func:`load_ranking_weights`, which reads the environment."""
        self._weights: RankingWeights = weights if weights is not None else load_ranking_weights()

    def rank(
        self,
        scan_result: Dict[str, Dict[str, SkillResult]],
    ) -> List[RankedSymbol]:
        """Score the usable symbols and return them, best first.

        Symbols with the same score keep their watchlist order. Failed symbols are left out
        without an error.
        """
        valid_entries = self._extract_valid_entries(scan_result)

        scored = []
        for symbol, recommendation, confidence, priority in valid_entries:
            trend, sentiment, valuation, quality = self._extract_evidence(
                scan_result.get(symbol), symbol
            )
            score, breakdown = self._score(
                recommendation, confidence, trend, sentiment, valuation, quality
            )
            scored.append(
                RankedSymbol(
                    symbol=symbol,
                    recommendation=recommendation,
                    confidence=confidence,
                    priority=priority,
                    score=score,
                    rank=0,  # set after sorting
                    score_breakdown=breakdown,
                )
            )

        scored.sort(key=lambda ranked_symbol: ranked_symbol.score, reverse=True)

        for position, ranked_symbol in enumerate(scored, start=1):
            ranked_symbol.rank = position

        return scored

    def _extract_valid_entries(
        self,
        scan_result: Dict[str, Dict[str, SkillResult]],
    ):
        """``(symbol, recommendation, confidence, priority)`` of every usable analysis."""
        valid = []

        for symbol, agent_result in scan_result.items():
            watchlist_result = agent_result.get("watchlist")

            if watchlist_result is None or watchlist_result.success is not True:
                continue

            output = watchlist_result.output
            if not isinstance(output, dict):
                continue

            watchlist_list = output.get("watchlist")
            if not isinstance(watchlist_list, list) or not watchlist_list:
                continue

            watchlist_entry = watchlist_list[0]
            if not isinstance(watchlist_entry, dict):
                continue

            recommendation = watchlist_entry.get("recommendation")
            confidence = watchlist_entry.get("confidence")
            priority = watchlist_entry.get("priority")

            if recommendation not in self._weights.recommendation_weight:
                continue
            if confidence not in self._weights.confidence_weight:
                continue

            valid.append((symbol, recommendation, confidence, priority))

        return valid

    def extract_failures(
        self,
        scan_result: Dict[str, Dict[str, SkillResult]],
    ) -> List[Tuple[str, str]]:
        """``(symbol, reason)`` for every symbol that :meth:`rank` leaves out."""
        valid_symbols = {entry[0] for entry in self._extract_valid_entries(scan_result)}
        failures: List[Tuple[str, str]] = []
        for symbol, agent_result in scan_result.items():
            if symbol in valid_symbols:
                continue
            failures.append((symbol, self._diagnose_failure(agent_result)))
        return failures

    def _diagnose_failure(self, agent_result: Dict[str, SkillResult]) -> str:
        """Why :meth:`_extract_valid_entries` refused this symbol. Keep the checks in the same
        order.
        """
        watchlist_result = agent_result.get("watchlist") if isinstance(agent_result, dict) else None

        if watchlist_result is None:
            return "missing 'watchlist' SkillResult"
        if watchlist_result.success is not True:
            return watchlist_result.error or "'watchlist' SkillResult was not successful"

        output = watchlist_result.output
        if not isinstance(output, dict):
            return "'watchlist' SkillResult.output is not a dict"

        watchlist_list = output.get("watchlist")
        if not isinstance(watchlist_list, list) or not watchlist_list:
            return "'watchlist' output has no watchlist entries"

        entry = watchlist_list[0]
        if not isinstance(entry, dict):
            return "watchlist entry is not a dict"

        recommendation = entry.get("recommendation")
        confidence = entry.get("confidence")

        # Pass a known failure status on as it is. "Unrecognized recommendation" would hide the real
        # reason.
        if recommendation in _FAILURE_STATUS_VALUES:
            return recommendation
        if recommendation not in self._weights.recommendation_weight:
            return f"unrecognized recommendation: {recommendation!r}"
        if confidence not in self._weights.confidence_weight:
            return f"unrecognized confidence: {confidence!r}"

        return "unknown"

    def _extract_evidence(
        self,
        agent_result: Optional[Dict[str, SkillResult]],
        symbol: str,
    ) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """``(trend, sentiment, valuation, quality)`` from the market analysis, ``None`` where
        missing.

        Never raises. Without an entry for ``symbol`` it uses the first one, because a scan
        analyses one symbol at a time.
        """
        market_result = (
            agent_result.get("market") if isinstance(agent_result, dict) else None
        )
        output = getattr(market_result, "output", None)
        if not isinstance(output, dict):
            return None, None, None, None

        stocks = output.get("stocks")
        if not isinstance(stocks, list) or not stocks:
            return None, None, None, None

        entry = next(
            (s for s in stocks if isinstance(s, dict) and s.get("symbol") == symbol),
            None,
        )
        if entry is None and isinstance(stocks[0], dict):
            entry = stocks[0]
        if not isinstance(entry, dict):
            return None, None, None, None

        price = entry.get("price")
        trend = price.get("trend") if isinstance(price, dict) else None

        news = entry.get("news")
        sentiment = news.get("overall_sentiment") if isinstance(news, dict) else None

        fundamental = entry.get("fundamental")
        valuation = fundamental.get("valuation") if isinstance(fundamental, dict) else None
        quality = fundamental.get("quality") if isinstance(fundamental, dict) else None

        return trend, sentiment, valuation, quality

    def _score(
        self,
        recommendation: str,
        confidence: str,
        trend: Optional[str] = None,
        sentiment: Optional[str] = None,
        valuation: Optional[str] = None,
        quality: Optional[str] = None,
    ) -> Tuple[int, ScoreBreakdown]:
        """The score and its breakdown.

        Recommendation and confidence are known to be valid here. The evidence is not, so an
        unknown value adds 0.
        """
        recommendation_weight = self._weights.recommendation_weight[recommendation]
        confidence_weight = self._weights.confidence_weight[confidence]

        recommendation_contribution = recommendation_weight * 10
        confidence_contribution = confidence_weight

        technical_contribution = self._weights.technical_weight.get(trend, 0)
        sentiment_contribution = self._weights.sentiment_weight.get(sentiment, 0)
        fundamental_valuation_contribution = self._weights.fundamental_valuation_weight.get(
            valuation, 0
        )
        fundamental_quality_contribution = self._weights.fundamental_quality_weight.get(
            quality, 0
        )

        breakdown = ScoreBreakdown(
            recommendation=recommendation,
            recommendation_weight=recommendation_weight,
            recommendation_contribution=recommendation_contribution,
            confidence=confidence,
            confidence_weight=confidence_weight,
            confidence_contribution=confidence_contribution,
            technical_trend=trend,
            technical_contribution=technical_contribution,
            sentiment=sentiment,
            sentiment_contribution=sentiment_contribution,
            fundamental_valuation=valuation,
            fundamental_valuation_contribution=fundamental_valuation_contribution,
            fundamental_quality=quality,
            fundamental_quality_contribution=fundamental_quality_contribution,
        )

        total_score = (
            recommendation_contribution
            + confidence_contribution
            + technical_contribution
            + sentiment_contribution
            + fundamental_valuation_contribution
            + fundamental_quality_contribution
        )

        return total_score, breakdown