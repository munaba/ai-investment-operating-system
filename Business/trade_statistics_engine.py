from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from Database.models import Trade


@dataclass
class TradeExecutionStatistics:
    """Counts, volume in shares, costs and first and last time of a list of trades.

    Trades carry no profit or loss, see ``PositionPerformanceStatistics`` for that.
    """

    total_trades: int
    buy_trades: int
    sell_trades: int
    total_volume: float
    total_fees: float
    total_tax: float
    first_trade_time: Optional[str]
    last_trade_time: Optional[str]


class TradeStatisticsEngine:
    """Summarizes trades. Reads no database."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(self, trades: List[Trade]) -> TradeExecutionStatistics:
        """Summarize ``trades``. It does not sort them: the first and last time are those of the
        first and last trade in the list, ``None`` for an empty list.
        """
        total_trades = 0
        buy_trades = 0
        sell_trades = 0
        total_volume = 0.0
        total_fees = 0.0
        total_tax = 0.0
        first_trade_time: Optional[str] = None
        last_trade_time: Optional[str] = None

        for trade in trades:
            total_trades += 1
            if trade.action == "BUY":
                buy_trades += 1
            elif trade.action == "SELL":
                sell_trades += 1
            total_volume += trade.quantity
            total_fees += trade.fee
            total_tax += trade.tax
            if first_trade_time is None:
                first_trade_time = trade.executed_at
            last_trade_time = trade.executed_at

        return TradeExecutionStatistics(
            total_trades=total_trades,
            buy_trades=buy_trades,
            sell_trades=sell_trades,
            total_volume=total_volume,
            total_fees=total_fees,
            total_tax=total_tax,
            first_trade_time=first_trade_time,
            last_trade_time=last_trade_time,
        )