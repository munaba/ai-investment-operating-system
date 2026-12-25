"""MarketRegimePerformanceEngine: profit and loss statistics per market regime.

The same calculation as ``StrategyPerformanceEngine``, grouped by regime.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class EpisodeRegimeOutcome:
    """One closed position episode.

    ``regime`` is ``trending``, ``ranging``, ``volatile`` or ``insufficient_data``.
    """

    regime: str
    realized_pnl: float


@dataclass
class MarketRegimePerformanceStatistics:
    """Statistics of all closed episodes of one regime. ``gross_loss`` and ``average_loss`` are
    positive numbers.
    """

    regime: str
    closed_episodes: int
    winning_episodes: int
    losing_episodes: int
    breakeven_episodes: int
    gross_profit: float
    gross_loss: float
    net_profit: float
    average_win: float
    average_loss: float


class MarketRegimePerformanceEngine:
    """Groups outcomes by regime. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(
        self, outcomes: List[EpisodeRegimeOutcome]
    ) -> Dict[str, MarketRegimePerformanceStatistics]:
        """Return the statistics per regime found in ``outcomes``."""
        grouped: Dict[str, List[float]] = {}
        for outcome in outcomes:
            grouped.setdefault(outcome.regime, []).append(outcome.realized_pnl)

        result: Dict[str, MarketRegimePerformanceStatistics] = {}
        for regime, pnls in grouped.items():
            winning_episodes = 0
            losing_episodes = 0
            breakeven_episodes = 0
            gross_profit = 0.0
            gross_loss = 0.0

            for realized_pnl in pnls:
                if realized_pnl > 0:
                    winning_episodes += 1
                    gross_profit += realized_pnl
                elif realized_pnl < 0:
                    losing_episodes += 1
                    gross_loss += abs(realized_pnl)
                else:
                    breakeven_episodes += 1

            net_profit = gross_profit - gross_loss
            average_win = gross_profit / winning_episodes if winning_episodes > 0 else 0.0
            average_loss = gross_loss / losing_episodes if losing_episodes > 0 else 0.0

            result[regime] = MarketRegimePerformanceStatistics(
                regime=regime,
                closed_episodes=len(pnls),
                winning_episodes=winning_episodes,
                losing_episodes=losing_episodes,
                breakeven_episodes=breakeven_episodes,
                gross_profit=gross_profit,
                gross_loss=gross_loss,
                net_profit=net_profit,
                average_win=average_win,
                average_loss=average_loss,
            )

        return result