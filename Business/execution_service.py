"""ExecutionService: fills a pending order on paper, in full, at the requested price.

There is no broker, no slippage and no partial fill. The fill price comes from
``Order.requested_price`` because ``Order.filled_price`` is 0.0 until the fill is recorded.
"""

from __future__ import annotations


from Business.execution_policy_config import ExecutionPolicy, load_execution_policy
from Core.exceptions import ValidationError
from Database.models import Trade
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.trade_repository import TradeRepository

_REASON_FILLED = "order filled by ExecutionService"

_BUY = "BUY"


class ExecutionService:
    """Stores the trade and marks the order FILLED. Cash and position are updated by other services.

    It opens no transaction. ``PaperTradingEngine`` wraps the whole chain in one.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        trade_repository: TradeRepository,
        execution_policy: ExecutionPolicy | None = None,
    ) -> None:
        self._order_repository = order_repository
        self._trade_repository = trade_repository
        self._execution_policy = execution_policy if execution_policy is not None else load_execution_policy()

    def execute_order(self, order_id: int, executed_at: str) -> Trade:
        """Store the trade of ``order_id`` and copy its price, quantity and time to the order.

        Raises:
            ValidationError: the order does not exist or is not PENDING. This also stops a second
                fill.
        """
        order = self._order_repository.get_by_id(order_id)
        if order is None:
            raise ValidationError(
                f"Order {order_id} not found",
                details={"order_id": order_id},
            )

        if order.status != "PENDING":
            raise ValidationError(
                f"Cannot execute order {order_id}: status is '{order.status}', expected 'PENDING'",
                details={"order_id": order_id, "status": order.status},
            )

        # ``PaperTradingEngine`` makes the same call for its cash check, so the stored fee and tax
        # match what that check required.
        fee, tax = self._execution_policy.fee_and_tax(order.action, order.quantity * order.requested_price)

        trade = self._trade_repository.create(
            order_id=order.order_id,
            account_id=order.account_id,
            symbol=order.symbol,
            action=order.action,
            quantity=order.quantity,
            fill_price=order.requested_price,
            fee=fee,
            tax=tax,
            executed_at=executed_at,
        )

        # Copy the values from the stored trade, so that order and trade cannot differ.
        self._order_repository.record_fill(
            order.order_id,
            status="FILLED",
            filled_price=trade.fill_price,
            filled_quantity=trade.quantity,
            filled_at=trade.executed_at,
            reason=_REASON_FILLED,
        )

        return trade