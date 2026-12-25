"""StrategyPerformanceService: paper results of trades that followed a scan and of manual trades.

``PositionManager`` starts a new ``Position`` row for every episode. So the Nth closed episode in
the trades of a symbol is the Nth closed position by id, and its ``realized_pnl`` is the result
of that episode. This order is the only link between the two.
"""

from __future__ import annotations

from typing import Dict, List

from Business.position_episode_replay_engine import (
    PositionEpisode,
    PositionEpisodeReplayEngine,
)
from Business.strategy_performance_engine import (
    EpisodeStrategyOutcome,
    StrategyPerformanceEngine,
    StrategyPerformanceStatistics,
)
from Business.trade_attribution_engine import (
    STRATEGY_MANUAL,
    STRATEGY_RECOMMENDATION_FOLLOWING,
)
from Core.exceptions import RepositoryError, ValidationError
from Database.models import Order
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.position_repository import PositionRepository
from Repository.persistence.trade_repository import TradeRepository

#: The trades of one episode carry both labels.
STRATEGY_MIXED = "mixed"

_POSITION_STATUS_CLOSED = "closed"


class StrategyPerformanceService:
    """Joins the closed episodes and positions of one account. Reads, never writes."""

    def __init__(
        self,
        account_repository: AccountRepository,
        trade_repository: TradeRepository,
        order_repository: OrderRepository,
        position_repository: PositionRepository,
        position_episode_replay_engine: PositionEpisodeReplayEngine,
        strategy_performance_engine: StrategyPerformanceEngine,
    ) -> None:
        self._account_repository = account_repository
        self._trade_repository = trade_repository
        self._order_repository = order_repository
        self._position_repository = position_repository
        self._position_episode_replay_engine = position_episode_replay_engine
        self._strategy_performance_engine = strategy_performance_engine

    def get_performance_by_strategy(
        self, account_id: str
    ) -> Dict[str, StrategyPerformanceStatistics]:
        """Statistics per strategy over all closed episodes of the account, ``{}`` without any.

        Raises:
            ValidationError: unknown account.
            RepositoryError: a trade has no order, or a symbol has a different number of closed
                episodes and closed positions. Matching them anyway would give a result to the
                wrong episode.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build strategy performance: account {account_id} not found",
                details={"account_id": account_id},
            )

        trades = self._trade_repository.list_by_account(account_id)

        # The replay works on one symbol at a time, oldest trade first.
        trades_by_symbol: Dict[str, List] = {}
        for trade in trades:
            trades_by_symbol.setdefault(trade.symbol, []).append(trade)

        # In order of position id, which is the order of the episodes.
        closed_positions_by_symbol: Dict[str, List] = {}
        for position in self._position_repository.list_by_account(account_id):
            if position.status == _POSITION_STATUS_CLOSED:
                closed_positions_by_symbol.setdefault(position.symbol, []).append(position)

        order_cache: Dict[int, Order] = {}
        outcomes: List[EpisodeStrategyOutcome] = []

        for symbol, symbol_trades in trades_by_symbol.items():
            episodes = self._position_episode_replay_engine.replay(symbol_trades)
            closed_episodes = [episode for episode in episodes if episode.closed]
            closed_positions = closed_positions_by_symbol.get(symbol, [])

            if len(closed_episodes) != len(closed_positions):
                raise RepositoryError(
                    "Cannot build strategy performance: closed episode count "
                    f"({len(closed_episodes)}) does not match closed Position count "
                    f"({len(closed_positions)}) for account {account_id} symbol {symbol}",
                    details={
                        "account_id": account_id,
                        "symbol": symbol,
                        "closed_episodes": len(closed_episodes),
                        "closed_positions": len(closed_positions),
                    },
                )

            for episode, position in zip(closed_episodes, closed_positions, strict=True):
                strategy = self._resolve_episode_strategy(episode, order_cache)
                outcomes.append(
                    EpisodeStrategyOutcome(
                        strategy=strategy, realized_pnl=position.realized_pnl
                    )
                )

        return self._strategy_performance_engine.calculate(outcomes)

    def _resolve_episode_strategy(
        self, episode: PositionEpisode, order_cache: Dict[int, Order]
    ) -> str:
        """One label for the episode: its own when all trades agree, otherwise ``mixed``.

        A trade follows a recommendation when its order has an ``analysis_snapshot_id``.
        ``order_cache`` is filled here and shared between episodes.
        """
        strategies_observed = set()

        for trade in episode.trades:
            order = order_cache.get(trade.order_id)
            if order is None:
                order = self._order_repository.get_by_id(trade.order_id)
                if order is None:
                    raise RepositoryError(
                        "Cannot build strategy performance: trade "
                        f"{trade.trade_id} references missing order {trade.order_id}",
                        details={"trade_id": trade.trade_id, "order_id": trade.order_id},
                    )
                order_cache[trade.order_id] = order

            strategies_observed.add(
                STRATEGY_RECOMMENDATION_FOLLOWING
                if order.analysis_snapshot_id is not None
                else STRATEGY_MANUAL
            )

            if len(strategies_observed) > 1:
                return STRATEGY_MIXED

        return next(iter(strategies_observed))