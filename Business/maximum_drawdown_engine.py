"""MaximumDrawdownEngine: the largest fall of an equity curve from its highest point so far.

    drawdown = (peak - equity) / peak
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class MaximumDrawdownResult:
    """``maximum_drawdown`` as a fraction: 0.25 is a fall of 25%."""

    maximum_drawdown: float


class MaximumDrawdownEngine:
    """Works on a list of equity values. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(self, equity_curve: List[float]) -> MaximumDrawdownResult:
        """Compute the largest drawdown of ``equity_curve`` (account values, oldest first).

        ``0.0`` with fewer than two points or without a fall. The first value must be above zero,
        because the formula divides by the peak.
        """
        if len(equity_curve) < 2:
            return MaximumDrawdownResult(maximum_drawdown=0.0)

        peak = equity_curve[0]
        maximum_drawdown = 0.0

        for equity in equity_curve:
            peak = max(peak, equity)
            drawdown = (peak - equity) / peak
            maximum_drawdown = max(maximum_drawdown, drawdown)

        return MaximumDrawdownResult(maximum_drawdown=maximum_drawdown)