"""TradeAttributionEngine: labels one trade with its strategy, market, signal, holding period and
risk category.

The caller looks up the values. Only the strategy and the risk category are decided here.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

from Database.models import Order, Trade
from Orchestration.decision_policy import DecisionPolicy

STRATEGY_RECOMMENDATION_FOLLOWING = "recommendation_following"
STRATEGY_MANUAL = "manual"

#: Fixed: there are no strategy versions yet.
STRATEGY_VERSION = "1"


@dataclass
class TradeAttribution:
    """The labels of one trade.

    ``market`` is the asset class of the account. ``signal_snapshot_id`` is ``None`` for a manual
    order or when the snapshot is gone. ``holding_period_seconds`` is ``None`` while the position
    is open. ``risk_category`` is NORMAL for a BUY and HIGH for a SELL.
    """

    trade_id: int
    order_id: int
    account_id: str
    symbol: str
    action: str
    strategy: str
    strategy_version: str
    market: str
    signal_snapshot_id: Optional[int]
    holding_period_seconds: Optional[float]
    risk_category: str


class TradeAttributionEngine:
    """Combines the values. Reads no database."""

    def __init__(self, decision_policy: DecisionPolicy) -> None:
        self._decision_policy = decision_policy

    def calculate(
        self,
        trade: Trade,
        order: Order,
        market: str,
        signal_snapshot_id: Optional[int],
        holding_period_seconds: Optional[float],
    ) -> TradeAttribution:
        """Label ``trade``. ``order`` must be the order it filled; this is not checked.

        The strategy is ``recommendation_following`` when the order has an
        ``analysis_snapshot_id``, otherwise ``manual``.
        """
        strategy = (
            STRATEGY_RECOMMENDATION_FOLLOWING
            if order.analysis_snapshot_id is not None
            else STRATEGY_MANUAL
        )

        policy_result = self._decision_policy.apply(
            SimpleNamespace(action=trade.action)
        )

        return TradeAttribution(
            trade_id=trade.trade_id,
            order_id=trade.order_id,
            account_id=trade.account_id,
            symbol=trade.symbol,
            action=trade.action,
            strategy=strategy,
            strategy_version=STRATEGY_VERSION,
            market=market,
            signal_snapshot_id=signal_snapshot_id,
            holding_period_seconds=holding_period_seconds,
            risk_category=policy_result.risk_level,
        )
