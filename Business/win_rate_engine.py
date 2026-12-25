"""WinRateEngine: winning positions divided by all counted positions, break-even included."""

from __future__ import annotations

from Business.position_performance_engine import PositionPerformanceStatistics


class WinRateEngine:
    """Works on :class:`PositionPerformanceStatistics`. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(self, statistics: PositionPerformanceStatistics) -> float:
        """The win rate as a fraction, ``0.0`` when no position was counted."""
        total_closed_positions = (
            statistics.winning_positions
            + statistics.losing_positions
            + statistics.breakeven_positions
        )

        if total_closed_positions == 0:
            return 0.0

        return statistics.winning_positions / total_closed_positions