"""ExecutionRateEngine: the share of finished orders that were filled.

It cannot measure "signals that became orders": an order refused by a pre-trade gate leaves no
row, and ``Order.analysis_snapshot_id`` is optional.
"""

from __future__ import annotations

from dataclasses import dataclass

from Repository.persistence.order_repository import OrderRepository

_ORDER_STATUS_FILLED = "FILLED"

#: No code creates partial fills yet. They are counted apart and never as filled.
_ORDER_STATUS_PARTIALLY_FILLED = "PARTIALLY_FILLED"

#: Orders with a final outcome. Orders still in progress are not counted. ``FailureRateEngine`` uses
#: the same set, but the two rates need not add up to 1: a cancelled, expired or partially filled
#: order is neither a failure nor a fill.
_ORDER_STATUSES_RESOLVED = frozenset(
    {"FILLED", "PARTIALLY_FILLED", "REJECTED", "CANCELLED", "EXPIRED"}
)


@dataclass
class ExecutionRateResult:
    """Order counts and ``execution_rate = filled_orders / resolved_total``.

    The three order counts add up to ``resolved_total``. The rate is ``0.0`` without finished
    orders, so check ``resolved_total`` before you read it as a result.
    """

    resolved_total: int
    filled_orders: int
    partially_filled_orders: int
    non_executed_orders: int
    execution_rate: float


class ExecutionRateEngine:
    """Reads every stored order. Reports the rate and does not judge it."""

    def __init__(self, order_repository: OrderRepository) -> None:
        self._order_repository = order_repository

    def calculate(self) -> ExecutionRateResult:
        """Compute the rate over all accounts and the full order history."""
        orders = self._order_repository.list_all()

        resolved_orders = [
            order for order in orders if order.status in _ORDER_STATUSES_RESOLVED
        ]
        resolved_total = len(resolved_orders)
        filled_orders = sum(
            1 for order in resolved_orders if order.status == _ORDER_STATUS_FILLED
        )
        partially_filled_orders = sum(
            1
            for order in resolved_orders
            if order.status == _ORDER_STATUS_PARTIALLY_FILLED
        )
        non_executed_orders = resolved_total - filled_orders - partially_filled_orders

        execution_rate = (
            0.0 if resolved_total == 0 else filled_orders / resolved_total
        )

        return ExecutionRateResult(
            resolved_total=resolved_total,
            filled_orders=filled_orders,
            partially_filled_orders=partially_filled_orders,
            non_executed_orders=non_executed_orders,
            execution_rate=execution_rate,
        )