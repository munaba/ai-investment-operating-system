"""MarketRegimeEngine: calls a window of closing prices volatile, trending or ranging.

* ``volatility``: population standard deviation of the daily returns.
* ``efficiency_ratio``: net move divided by the sum of all daily moves (Kaufman). 1 is a straight
  line, 0 ends where it started.

Volatility is checked first: a wide-swinging market matters more for risk than its direction.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence

REGIME_TRENDING = "trending"
REGIME_RANGING = "ranging"
REGIME_VOLATILE = "volatile"

STATUS_INSUFFICIENT_DATA = "insufficient_data"
STATUS_CLASSIFIED = "classified"

#: Three weeks of trading days. A shorter window says nothing: with two closes the efficiency ratio
#: is always 1.
MIN_BARS: int = 15

#: Daily standard deviation (2.5%) from which a window is volatile. A fixed choice, not fitted to
#: data.
VOLATILITY_THRESHOLD: float = 0.025

#: Efficiency ratio from which a calmer window is trending. A fixed choice, not fitted to data.
TREND_EFFICIENCY_THRESHOLD: float = 0.4


@dataclass
class MarketRegimeClassification:
    """Result for one window. All but ``status`` and ``bar_count`` are ``None`` for
    ``insufficient_data``; ``bar_count`` is always the number of closes received.
    """

    status: str
    regime: Optional[str]
    volatility: Optional[float]
    efficiency_ratio: Optional[float]
    bar_count: int


class MarketRegimeEngine:
    """The same closes always give the same result."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def classify(self, closes: Sequence[float]) -> MarketRegimeClassification:
        """Classify ``closes`` (oldest first). Too few or non-positive prices give
        ``insufficient_data``, not an error.
        """
        bar_count = len(closes)

        if bar_count < MIN_BARS:
            return MarketRegimeClassification(
                status=STATUS_INSUFFICIENT_DATA,
                regime=None,
                volatility=None,
                efficiency_ratio=None,
                bar_count=bar_count,
            )

        # A return from a price of zero or less is undefined.
        if any(close <= 0 for close in closes):
            return MarketRegimeClassification(
                status=STATUS_INSUFFICIENT_DATA,
                regime=None,
                volatility=None,
                efficiency_ratio=None,
                bar_count=bar_count,
            )

        returns: List[float] = [
            (closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, bar_count)
        ]

        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
        volatility = math.sqrt(variance)

        total_absolute_move = sum(
            abs(closes[i] - closes[i - 1]) for i in range(1, bar_count)
        )
        net_move = abs(closes[-1] - closes[0])
        efficiency_ratio = (
            net_move / total_absolute_move if total_absolute_move > 0 else 0.0
        )

        if volatility >= VOLATILITY_THRESHOLD:
            regime = REGIME_VOLATILE
        elif efficiency_ratio >= TREND_EFFICIENCY_THRESHOLD:
            regime = REGIME_TRENDING
        else:
            regime = REGIME_RANGING

        return MarketRegimeClassification(
            status=STATUS_CLASSIFIED,
            regime=regime,
            volatility=volatility,
            efficiency_ratio=efficiency_ratio,
            bar_count=bar_count,
        )