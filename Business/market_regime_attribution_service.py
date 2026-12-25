"""MarketRegimeAttributionService: paper results per market regime, and the watchlist today.

The regime of a position episode is the one on the day it opened, because the entry decision was
made in that market. It is computed again from daily prices on every call and never stored.
"""

from __future__ import annotations

from typing import Dict, List

from Business.market_regime_engine import STATUS_CLASSIFIED, STATUS_INSUFFICIENT_DATA
from Business.market_regime_performance_engine import (
    EpisodeRegimeOutcome,
    MarketRegimePerformanceEngine,
    MarketRegimePerformanceStatistics,
)
from Business.market_regime_service import MarketRegimeService
from Business.position_episode_replay_engine import PositionEpisodeReplayEngine
from Core.exceptions import RepositoryError, ValidationError
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.position_repository import PositionRepository
from Repository.persistence.trade_repository import TradeRepository
from Repository.persistence.watchlist_repository import WatchlistRepository

#: Its own group for episodes and symbols without enough price history. Never dropped.
REGIME_INSUFFICIENT_DATA = STATUS_INSUFFICIENT_DATA

_POSITION_STATUS_CLOSED = "closed"


class MarketRegimeAttributionService:
    """Joins closed episodes, positions and regimes of one account. Reads, never writes."""

    def __init__(
        self,
        account_repository: AccountRepository,
        trade_repository: TradeRepository,
        position_repository: PositionRepository,
        watchlist_repository: WatchlistRepository,
        position_episode_replay_engine: PositionEpisodeReplayEngine,
        market_regime_service: MarketRegimeService,
        market_regime_performance_engine: MarketRegimePerformanceEngine,
    ) -> None:
        self._account_repository = account_repository
        self._trade_repository = trade_repository
        self._position_repository = position_repository
        self._watchlist_repository = watchlist_repository
        self._position_episode_replay_engine = position_episode_replay_engine
        self._market_regime_service = market_regime_service
        self._market_regime_performance_engine = market_regime_performance_engine

    def get_performance_by_regime(
        self, account_id: str
    ) -> Dict[str, MarketRegimePerformanceStatistics]:
        """Statistics per regime over all closed episodes of the account, ``{}`` without any.

        The Nth closed episode of a symbol is its Nth closed ``Position`` row, see
        ``StrategyPerformanceService``.

        Raises:
            ValidationError: unknown account.
            RepositoryError: a symbol has a different number of closed episodes and closed
                positions.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build market regime performance: account {account_id} not found",
                details={"account_id": account_id},
            )

        trades = self._trade_repository.list_by_account(account_id)

        trades_by_symbol: Dict[str, List] = {}
        for trade in trades:
            trades_by_symbol.setdefault(trade.symbol, []).append(trade)

        closed_positions_by_symbol: Dict[str, List] = {}
        for position in self._position_repository.list_by_account(account_id):
            if position.status == _POSITION_STATUS_CLOSED:
                closed_positions_by_symbol.setdefault(position.symbol, []).append(position)

        outcomes: List[EpisodeRegimeOutcome] = []

        for symbol, symbol_trades in trades_by_symbol.items():
            episodes = self._position_episode_replay_engine.replay(symbol_trades)
            closed_episodes = [episode for episode in episodes if episode.closed]
            closed_positions = closed_positions_by_symbol.get(symbol, [])

            if len(closed_episodes) != len(closed_positions):
                raise RepositoryError(
                    "Cannot build market regime performance: closed episode count "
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
                regime = self._resolve_episode_regime(episode)
                outcomes.append(
                    EpisodeRegimeOutcome(regime=regime, realized_pnl=position.realized_pnl)
                )

        return self._market_regime_performance_engine.calculate(outcomes)

    def get_market_condition_variety(self) -> Dict[str, object]:
        """Classify every watchlist symbol at the latest prices.

        Returns ``observed_regimes`` (sorted), ``regime_count``, ``symbols_classified``,
        ``symbols_insufficient_data`` and ``per_symbol`` (symbol to regime). Symbols without
        enough data do not count as a regime.
        """
        symbols = self._watchlist_repository.list_all()

        per_symbol: Dict[str, str] = {}
        observed_regimes = set()
        symbols_classified = 0
        symbols_insufficient_data = 0

        for symbol in symbols:
            classification = self._market_regime_service.classify_symbol_regime(symbol)
            if classification.status == STATUS_CLASSIFIED:
                per_symbol[symbol] = classification.regime
                observed_regimes.add(classification.regime)
                symbols_classified += 1
            else:
                per_symbol[symbol] = REGIME_INSUFFICIENT_DATA
                symbols_insufficient_data += 1

        return {
            "observed_regimes": sorted(observed_regimes),
            "regime_count": len(observed_regimes),
            "symbols_classified": symbols_classified,
            "symbols_insufficient_data": symbols_insufficient_data,
            "per_symbol": per_symbol,
        }

    def _resolve_episode_regime(self, episode) -> str:
        """The regime of the symbol on the day the episode opened."""
        opening_trade = episode.opening_trade
        classification = self._market_regime_service.classify_symbol_regime(
            opening_trade.symbol, as_of=opening_trade.executed_at
        )
        if classification.status == STATUS_CLASSIFIED:
            return classification.regime
        return REGIME_INSUFFICIENT_DATA