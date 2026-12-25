"""ExpectancyEngine: the average profit or loss to expect per position.

    expectancy = win_rate * average_win - loss_rate * average_loss

Both rates divide by all counted positions, so break-even positions lower both.
"""

from __future__ import annotations

from dataclasses import dataclass

from Business.position_performance_engine import PositionPerformanceStatistics


@dataclass
class ExpectancyResult:
    """``expectancy`` in account currency, ``0.0`` without positions."""

    expectancy: float


class ExpectancyEngine:
    """Works on :class:`PositionPerformanceStatistics`. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(
        self, statistics: PositionPerformanceStatistics
    ) -> ExpectancyResult:
        """Compute the expectancy, ``0.0`` when no position was counted."""
        total_closed_positions = (
            statistics.winning_positions
            + statistics.losing_positions
            + statistics.breakeven_positions
        )

        if total_closed_positions == 0:
            return ExpectancyResult(expectancy=0.0)

        win_rate = statistics.winning_positions / total_closed_positions
        loss_rate = statistics.losing_positions / total_closed_positions

        expectancy = (win_rate * statistics.average_win) - (
            loss_rate * statistics.average_loss
        )

        return ExpectancyResult(expectancy=expectancy)