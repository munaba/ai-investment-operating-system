"""TradeAttributionService: labels every trade of an account, and groups trades by a label."""

from __future__ import annotations

from typing import Any, Dict, List

from Business.trade_attribution_engine import TradeAttribution, TradeAttributionEngine
from Business.trade_holding_period_engine import TradeHoldingPeriodEngine
from Core.exceptions import RepositoryError, ValidationError
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.snapshot_repository import SnapshotRepository
from Repository.persistence.trade_repository import TradeRepository

#: The names a caller can group by, and the field each one stands for.
GROUPING_DIMENSIONS: Dict[str, str] = {
    "strategy": "strategy",
    "market": "market",
    "signal": "signal_snapshot_id",
    "holding_period": "holding_period_seconds",
    "risk_category": "risk_category",
}


def group_trade_attributions(
    attributions: List[TradeAttribution], dimension: str
) -> Dict[Any, List[TradeAttribution]]:
    """Group ``attributions`` by one of the names in ``GROUPING_DIMENSIONS``, keeping their order.

    Raises:
        ValueError: unknown ``dimension``.
    """
    field_name = GROUPING_DIMENSIONS.get(dimension)
    if field_name is None:
        raise ValueError(
            f"Unknown attribution dimension {dimension!r}; expected one of "
            f"{sorted(GROUPING_DIMENSIONS)}"
        )

    groups: Dict[Any, List[TradeAttribution]] = {}
    for attribution in attributions:
        key = getattr(attribution, field_name)
        groups.setdefault(key, []).append(attribution)
    return groups


class TradeAttributionService:
    """Loads orders and snapshots for the trades of one account. Reads, never writes."""

    def __init__(
        self,
        account_repository: AccountRepository,
        trade_repository: TradeRepository,
        order_repository: OrderRepository,
        snapshot_repository: SnapshotRepository,
        trade_attribution_engine: TradeAttributionEngine,
        trade_holding_period_engine: TradeHoldingPeriodEngine,
    ) -> None:
        self._account_repository = account_repository
        self._trade_repository = trade_repository
        self._order_repository = order_repository
        self._snapshot_repository = snapshot_repository
        self._trade_attribution_engine = trade_attribution_engine
        self._trade_holding_period_engine = trade_holding_period_engine

    def get_attribution(self, account_id: str) -> List[TradeAttribution]:
        """One attribution per trade, oldest first.

        Raises:
            ValidationError: unknown account.
            RepositoryError: a trade has no order.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build trade attribution: account {account_id} not found",
                details={"account_id": account_id},
            )

        trades = self._trade_repository.list_by_account(account_id)

        # The holding period is computed per symbol, oldest trade first.
        trades_by_symbol: Dict[str, List] = {}
        for trade in trades:
            trades_by_symbol.setdefault(trade.symbol, []).append(trade)

        holding_periods: Dict[int, Any] = {}
        for symbol_trades in trades_by_symbol.values():
            holding_periods.update(
                self._trade_holding_period_engine.calculate(symbol_trades)
            )

        order_cache: Dict[int, Any] = {}
        snapshot_exists_cache: Dict[int, bool] = {}
        attributions: List[TradeAttribution] = []

        for trade in trades:
            order = order_cache.get(trade.order_id)
            if order is None:
                order = self._order_repository.get_by_id(trade.order_id)
                if order is None:
                    # The foreign key forbids this, so the database is damaged. Calling the trade
                    # "manual" would hide that.
                    raise RepositoryError(
                        f"Cannot build trade attribution: trade {trade.trade_id} "
                        f"references missing order {trade.order_id}",
                        details={"trade_id": trade.trade_id, "order_id": trade.order_id},
                    )
                order_cache[trade.order_id] = order

            signal_snapshot_id = None
            if order is not None and order.analysis_snapshot_id is not None:
                candidate_id = order.analysis_snapshot_id
                if candidate_id not in snapshot_exists_cache:
                    snapshot = self._snapshot_repository.get_by_id(candidate_id)
                    snapshot_exists_cache[candidate_id] = snapshot is not None
                if snapshot_exists_cache[candidate_id]:
                    signal_snapshot_id = candidate_id

            attribution = self._trade_attribution_engine.calculate(
                trade=trade,
                order=order,
                market=account.asset_class,
                signal_snapshot_id=signal_snapshot_id,
                holding_period_seconds=holding_periods.get(trade.trade_id),
            )
            attributions.append(attribution)

        return attributions

    def get_attribution_grouped(
        self, account_id: str, dimension: str
    ) -> Dict[Any, List[TradeAttribution]]:
        """Like :func:`group_trade_attributions`, for the trades of ``account_id``."""
        attributions = self.get_attribution(account_id)
        return group_trade_attributions(attributions, dimension)
