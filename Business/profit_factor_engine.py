"""ProfitFactorEngine: gross profit divided by gross loss."""

from __future__ import annotations

from dataclasses import dataclass

from Business.position_performance_engine import PositionPerformanceStatistics


@dataclass
class ProfitFactorResult:
    """``profit_factor``, ``0.0`` when there is no loss. So 0.0 can also mean "only wins"."""

    profit_factor: float


class ProfitFactorEngine:
    """Works on :class:`PositionPerformanceStatistics`. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(
        self, statistics: PositionPerformanceStatistics
    ) -> ProfitFactorResult:
        """Compute ``gross_profit / gross_loss``. Returns ``0.0`` without losses, not infinity."""
        if statistics.gross_loss == 0:
            return ProfitFactorResult(profit_factor=0.0)

        return ProfitFactorResult(
            profit_factor=statistics.gross_profit / statistics.gross_loss
        )