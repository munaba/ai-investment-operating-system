"""TradeHoldingPeriodEngine: how long the position behind each trade was held.

An episode starts with the first BUY from zero and ends with the SELL that brings the quantity
back to exactly zero. More buys or partial sells in between do not restart or end it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from Database.models import Trade

_ACTION_BUY = "BUY"
_ACTION_SELL = "SELL"


class TradeHoldingPeriodEngine:
    """Replays trades in memory, with the same episode rules as ``PositionManager``."""

    def __init__(self) -> None:
        """Nothing to set up."""

    def calculate(self, trades: List[Trade]) -> Dict[int, Optional[float]]:
        """Seconds from the opening BUY to the closing SELL, by ``trade_id``.

        All trades of an episode get the same value, ``None`` while it is open.

        Args:
            trades: all trades of one account and one symbol, oldest first. Mixed symbols or
                accounts give a wrong result without an error.
        """
        result: Dict[int, Optional[float]] = {}

        quantity_open = 0.0
        episode_opened_at: Optional[str] = None
        episode_trade_ids: List[int] = []

        for trade in trades:
            if trade.action == _ACTION_BUY:
                if quantity_open == 0.0:
                    episode_opened_at = trade.executed_at
                    episode_trade_ids = []
                quantity_open += trade.quantity
                episode_trade_ids.append(trade.trade_id)
                result[trade.trade_id] = None

            elif trade.action == _ACTION_SELL:
                episode_trade_ids.append(trade.trade_id)
                quantity_open -= trade.quantity

                if quantity_open == 0.0:
                    holding_period_seconds = (
                        _parse(trade.executed_at) - _parse(episode_opened_at)
                    ).total_seconds()
                    for episode_trade_id in episode_trade_ids:
                        result[episode_trade_id] = holding_period_seconds
                    quantity_open = 0.0
                    episode_opened_at = None
                    episode_trade_ids = []
                else:
                    result[trade.trade_id] = None

            else:
                # Neither BUY nor SELL: belongs to no episode.
                result[trade.trade_id] = None

        return result


def _parse(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp)
