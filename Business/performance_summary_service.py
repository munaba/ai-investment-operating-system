"""PerformanceSummaryService: runs the six statistics engines and collects their results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from Business.expectancy_engine import ExpectancyEngine, ExpectancyResult
from Business.maximum_drawdown_engine import (
    MaximumDrawdownEngine,
    MaximumDrawdownResult,
)
from Business.position_performance_engine import (
    PositionPerformanceEngine,
    PositionPerformanceStatistics,
)
from Business.profit_factor_engine import ProfitFactorEngine, ProfitFactorResult
from Business.trade_statistics_engine import (
    TradeExecutionStatistics,
    TradeStatisticsEngine,
)
from Business.win_rate_engine import WinRateEngine
from Database.models import Position, Trade


@dataclass
class PerformanceSummary:
    """The results of the six engines, unchanged."""

    trade_statistics: TradeExecutionStatistics
    position_statistics: PositionPerformanceStatistics
    win_rate: float
    expectancy: ExpectancyResult
    profit_factor: ProfitFactorResult
    maximum_drawdown: MaximumDrawdownResult


class PerformanceSummaryService:
    """Calculates nothing itself. Reads no database."""

    def __init__(
        self,
        trade_statistics_engine: TradeStatisticsEngine,
        position_performance_engine: PositionPerformanceEngine,
        win_rate_engine: WinRateEngine,
        expectancy_engine: ExpectancyEngine,
        profit_factor_engine: ProfitFactorEngine,
        maximum_drawdown_engine: MaximumDrawdownEngine,
    ) -> None:
        self._trade_statistics_engine = trade_statistics_engine
        self._position_performance_engine = position_performance_engine
        self._win_rate_engine = win_rate_engine
        self._expectancy_engine = expectancy_engine
        self._profit_factor_engine = profit_factor_engine
        self._maximum_drawdown_engine = maximum_drawdown_engine

    def build(
        self,
        trades: List[Trade],
        positions: List[Position],
        equity_curve: List[float],
    ) -> PerformanceSummary:
        """Run the engines. The win rate, expectancy and profit factor use the position
        statistics.
        """
        trade_statistics = self._trade_statistics_engine.calculate(trades)
        position_statistics = self._position_performance_engine.calculate(
            positions
        )
        win_rate = self._win_rate_engine.calculate(position_statistics)
        expectancy = self._expectancy_engine.calculate(position_statistics)
        profit_factor = self._profit_factor_engine.calculate(
            position_statistics
        )
        maximum_drawdown = self._maximum_drawdown_engine.calculate(
            equity_curve
        )

        return PerformanceSummary(
            trade_statistics=trade_statistics,
            position_statistics=position_statistics,
            win_rate=win_rate,
            expectancy=expectancy,
            profit_factor=profit_factor,
            maximum_drawdown=maximum_drawdown,
        )