"""RankingWeights: the weights ``RankingEngine`` scores a symbol with, from environment variables.

Evidence that is missing or unknown scores 0, so it never counts for or against a symbol.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple

from Core.config import config

#: The recommendation weight is multiplied by 10 in ``RankingEngine``.
_DEFAULT_RECOMMENDATION_WEIGHT: Dict[str, int] = {"BUY": 3, "WAIT": 2, "SELL": 1}
_DEFAULT_CONFIDENCE_WEIGHT: Dict[str, int] = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}

#: Small next to the factor 10 of the recommendation, so evidence mostly orders symbols with the
#: same recommendation. All four together add at most 8 or take away at most 8, so a WAIT with good
#: evidence can still pass a BUY with bad evidence.
_DEFAULT_TECHNICAL_WEIGHT: Dict[str, int] = {"bullish": 2, "neutral": 0, "bearish": -2}
_DEFAULT_SENTIMENT_WEIGHT: Dict[str, int] = {"positive": 2, "neutral": 0, "negative": -2}
_DEFAULT_FUNDAMENTAL_VALUATION_WEIGHT: Dict[str, int] = {
    "undervalued": 2,
    "fair": 0,
    "overvalued": -2,
}
_DEFAULT_FUNDAMENTAL_QUALITY_WEIGHT: Dict[str, int] = {"strong": 2, "weak": -2}

#: The values ``WatchlistAnalysisSkill`` produces for a usable analysis. ``RankingEngine`` drops a
#: symbol with any other value. Not configurable: that would change which analyses count as failed.
RECOMMENDATION_KEYS: Tuple[str, ...] = ("BUY", "WAIT", "SELL")
CONFIDENCE_KEYS: Tuple[str, ...] = ("HIGH", "MEDIUM", "LOW")

#: The values the price, news and fundamental tools produce, without ``unknown``. Any other value
#: scores 0 and does not drop the symbol.
TECHNICAL_KEYS: Tuple[str, ...] = ("bullish", "neutral", "bearish")
SENTIMENT_KEYS: Tuple[str, ...] = ("positive", "neutral", "negative")
FUNDAMENTAL_VALUATION_KEYS: Tuple[str, ...] = ("undervalued", "fair", "overvalued")
FUNDAMENTAL_QUALITY_KEYS: Tuple[str, ...] = ("strong", "weak")


@dataclass(frozen=True)
class RankingWeights:
    """One weight table per component, each from a value such as ``BUY`` to its weight."""

    recommendation_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_RECOMMENDATION_WEIGHT)
    )
    confidence_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_CONFIDENCE_WEIGHT)
    )
    technical_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_TECHNICAL_WEIGHT)
    )
    sentiment_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_SENTIMENT_WEIGHT)
    )
    fundamental_valuation_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_FUNDAMENTAL_VALUATION_WEIGHT)
    )
    fundamental_quality_weight: Dict[str, int] = field(
        default_factory=lambda: dict(_DEFAULT_FUNDAMENTAL_QUALITY_WEIGHT)
    )


def _read_weight_table(
    env_prefix: str,
    keys: Tuple[str, ...],
    defaults: Dict[str, int],
) -> Dict[str, int]:
    """Read ``{env_prefix}_{KEY}`` for every key. A missing variable gives the default of
    that key.
    """
    return {
        key: config.get_int(f"{env_prefix}_{key.upper()}", defaults[key])
        for key in keys
    }


def load_ranking_weights() -> RankingWeights:
    """Build the weights from the environment. Every variable is optional.

        RANKING_WEIGHT_RECOMMENDATION_BUY                 (default 3)
        RANKING_WEIGHT_RECOMMENDATION_WAIT                (default 2)
        RANKING_WEIGHT_RECOMMENDATION_SELL                (default 1)
        RANKING_WEIGHT_CONFIDENCE_HIGH                    (default 3)
        RANKING_WEIGHT_CONFIDENCE_MEDIUM                  (default 2)
        RANKING_WEIGHT_CONFIDENCE_LOW                     (default 1)
        RANKING_WEIGHT_TECHNICAL_BULLISH                  (default 2)
        RANKING_WEIGHT_TECHNICAL_NEUTRAL                  (default 0)
        RANKING_WEIGHT_TECHNICAL_BEARISH                  (default -2)
        RANKING_WEIGHT_SENTIMENT_POSITIVE                 (default 2)
        RANKING_WEIGHT_SENTIMENT_NEUTRAL                  (default 0)
        RANKING_WEIGHT_SENTIMENT_NEGATIVE                 (default -2)
        RANKING_WEIGHT_FUNDAMENTAL_VALUATION_UNDERVALUED  (default 2)
        RANKING_WEIGHT_FUNDAMENTAL_VALUATION_FAIR         (default 0)
        RANKING_WEIGHT_FUNDAMENTAL_VALUATION_OVERVALUED   (default -2)
        RANKING_WEIGHT_FUNDAMENTAL_QUALITY_STRONG         (default 2)
        RANKING_WEIGHT_FUNDAMENTAL_QUALITY_WEAK           (default -2)

    Raises:
        ConfigurationError: a variable is not an integer.
    """
    return RankingWeights(
        recommendation_weight=_read_weight_table(
            "RANKING_WEIGHT_RECOMMENDATION",
            RECOMMENDATION_KEYS,
            _DEFAULT_RECOMMENDATION_WEIGHT,
        ),
        confidence_weight=_read_weight_table(
            "RANKING_WEIGHT_CONFIDENCE",
            CONFIDENCE_KEYS,
            _DEFAULT_CONFIDENCE_WEIGHT,
        ),
        technical_weight=_read_weight_table(
            "RANKING_WEIGHT_TECHNICAL",
            TECHNICAL_KEYS,
            _DEFAULT_TECHNICAL_WEIGHT,
        ),
        sentiment_weight=_read_weight_table(
            "RANKING_WEIGHT_SENTIMENT",
            SENTIMENT_KEYS,
            _DEFAULT_SENTIMENT_WEIGHT,
        ),
        fundamental_valuation_weight=_read_weight_table(
            "RANKING_WEIGHT_FUNDAMENTAL_VALUATION",
            FUNDAMENTAL_VALUATION_KEYS,
            _DEFAULT_FUNDAMENTAL_VALUATION_WEIGHT,
        ),
        fundamental_quality_weight=_read_weight_table(
            "RANKING_WEIGHT_FUNDAMENTAL_QUALITY",
            FUNDAMENTAL_QUALITY_KEYS,
            _DEFAULT_FUNDAMENTAL_QUALITY_WEIGHT,
        ),
    )