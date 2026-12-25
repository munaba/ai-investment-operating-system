from __future__ import annotations

from dataclasses import dataclass
from typing import List

from Database.models import Position


@dataclass
class PositionPerformanceStatistics:
    """Profit and loss counts and sums over positions, in account currency.

    ``gross_loss`` and ``average_loss`` are positive numbers. The win rate, expectancy and profit
    factor are computed from this object.
    """

    winning_positions: int
    losing_positions: int
    breakeven_positions: int
    gross_profit: float
    gross_loss: float
    net_profit: float
    average_win: float
    average_loss: float


class PositionPerformanceEngine:
    """Reads ``Position.realized_pnl`` and does not look at the status.

    An open position without a sale has a realized result of 0, so it counts as break-even.
    """

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(self, positions: List[Position]) -> PositionPerformanceStatistics:
        """Summarize ``positions``. All values are zero for an empty list."""
        winning_positions = 0
        losing_positions = 0
        breakeven_positions = 0
        gross_profit = 0.0
        gross_loss = 0.0

        for position in positions:
            realized_pnl = position.realized_pnl
            if realized_pnl > 0:
                winning_positions += 1
                gross_profit += realized_pnl
            elif realized_pnl < 0:
                losing_positions += 1
                gross_loss += abs(realized_pnl)
            else:
                breakeven_positions += 1

        net_profit = gross_profit - gross_loss
        average_win = gross_profit / winning_positions if winning_positions > 0 else 0.0
        average_loss = gross_loss / losing_positions if losing_positions > 0 else 0.0

        return PositionPerformanceStatistics(
            winning_positions=winning_positions,
            losing_positions=losing_positions,
            breakeven_positions=breakeven_positions,
            gross_profit=gross_profit,
            gross_loss=gross_loss,
            net_profit=net_profit,
            average_win=average_win,
            average_loss=average_loss,
        )