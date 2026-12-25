"""PositionEpisodeReplayEngine: groups the trades of one symbol into position episodes.

An episode starts with the first BUY from zero and ends with the SELL that brings the quantity
back to zero. ``TradeHoldingPeriodEngine`` decides when an episode is closed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from Business.trade_holding_period_engine import TradeHoldingPeriodEngine
from Database.models import Trade


@dataclass
class PositionEpisode:
    """One episode with its trades, oldest first. ``closed`` is ``False`` while shares are still
    held.
    """

    account_id: str
    symbol: str
    opening_trade: Trade
    trades: List[Trade] = field(default_factory=list)
    closed: bool = False


class PositionEpisodeReplayEngine:
    """Reads only the trades it is given, not ``Position``."""

    def __init__(self, trade_holding_period_engine: TradeHoldingPeriodEngine) -> None:
        self._trade_holding_period_engine = trade_holding_period_engine

    def replay(self, trades: List[Trade]) -> List[PositionEpisode]:
        """Return the episodes in order, the last one possibly still open.

        Args:
            trades: all trades of one account and one symbol, oldest first. Mixed symbols or
                accounts give a wrong result without an error.
        """
        episodes: List[PositionEpisode] = []
        current_episode: PositionEpisode = None  # type: ignore[assignment]

        for index, trade in enumerate(trades):
            if trade.action not in ("BUY", "SELL"):
                continue

            if current_episode is None:
                current_episode = PositionEpisode(
                    account_id=trade.account_id,
                    symbol=trade.symbol,
                    opening_trade=trade,
                    trades=[],
                    closed=False,
                )

            current_episode.trades.append(trade)

            if trade.action == "SELL":
                # Ask about the trades up to this SELL, not about the full list. In the full list a
                # partial SELL of an episode that closes later already carries the holding period of
                # that episode, so it would look like the closing one.
                prefix_holding_periods = self._trade_holding_period_engine.calculate(
                    trades[: index + 1]
                )
                if prefix_holding_periods.get(trade.trade_id) is not None:
                    current_episode.closed = True
                    episodes.append(current_episode)
                    current_episode = None

        if current_episode is not None:
            episodes.append(current_episode)

        return episodes