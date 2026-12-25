"""RecommendationService: the ranked symbols without their score, for reports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from Business.ranking_engine import RankedSymbol


@dataclass
class Recommendation:
    """One ranked symbol. ``priority`` is the position the watchlist analysis gave, ``rank`` the one
    over the whole watchlist.
    """

    symbol: str
    recommendation: str
    confidence: str
    priority: int
    rank: int


class RecommendationService:
    """Copies fields. Does not sort or filter."""

    def build_recommendations(
        self,
        ranked_symbols: List[RankedSymbol],
    ) -> List[Recommendation]:
        """One recommendation per ranked symbol, in the same order."""
        return [
            Recommendation(
                symbol=ranked_symbol.symbol,
                recommendation=ranked_symbol.recommendation,
                confidence=ranked_symbol.confidence,
                priority=ranked_symbol.priority,
                rank=ranked_symbol.rank,
            )
            for ranked_symbol in ranked_symbols
        ]