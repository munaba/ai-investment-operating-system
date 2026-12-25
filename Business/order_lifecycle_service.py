"""OrderLifecycleService: creates orders and controls their status.

    NEW -> VALIDATED -> PENDING    the order is well formed
    NEW -> REJECTED                it is not
    PENDING -> REJECTED            execution failed and was rolled back

``ExecutionService`` sets FILLED itself. The other statuses exist in the database but no code
sets them.
"""

from __future__ import annotations

from typing import Optional

from Core.exceptions import ValidationError
from Database.models import Order
from Repository.persistence.order_repository import OrderRepository

#: Reason codes stored on a rejected order. INSUFFICIENT_MINIMUM_LOT is never used here:
#: ``PaperTradingEngine`` checks the lot size before an order exists.
REASON_INVALID_SYMBOL = "INVALID_SYMBOL"
REASON_INVALID_ACTION = "INVALID_ACTION"
REASON_INVALID_QUANTITY = "INVALID_QUANTITY"
REASON_INVALID_PRICE = "INVALID_PRICE"
REASON_INSUFFICIENT_MINIMUM_LOT = "INSUFFICIENT_MINIMUM_LOT"

REJECTION_REASONS: tuple[str, ...] = (
    REASON_INVALID_SYMBOL,
    REASON_INVALID_ACTION,
    REASON_INVALID_QUANTITY,
    REASON_INVALID_PRICE,
    REASON_INSUFFICIENT_MINIMUM_LOT,
)

_REASON_VALIDATED = "structural validation passed"
_REASON_PENDING = "queued after validation"

#: Checked here because ``OrderRepository`` accepts any action.
_VALID_ACTIONS = ("BUY", "SELL")

#: Allowed next statuses. A status that is not a key cannot change here.
_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "NEW": frozenset({"VALIDATED", "REJECTED"}),
    "VALIDATED": frozenset({"PENDING"}),
    "PENDING": frozenset({"REJECTED"}),  # execution failed and was rolled back
}


class OrderLifecycleService:
    """The only place that creates an order. Opens no transaction."""

    def __init__(self, order_repository: OrderRepository) -> None:
        self._order_repository = order_repository

    def create_order(
        self,
        account_id: str,
        symbol: str,
        action: str,
        quantity: float,
        requested_price: float,
        analysis_snapshot_id: Optional[int] = None,
    ) -> Order:
        """Store a new order, check it and return it as PENDING or REJECTED.

        A malformed order does not raise: it is stored as REJECTED with a reason code.

        Args:
            account_id: not checked here.
            analysis_snapshot_id: the ``RankingSnapshot`` behind the decision, ``None`` for a
                manual order.
        """
        order = self._order_repository.create(
            account_id=account_id,
            symbol=symbol,
            action=action,
            quantity=quantity,
            requested_price=requested_price,
            filled_price=0.0,
            status="NEW",
            reason="",
            analysis_snapshot_id=analysis_snapshot_id,
        )

        rejection_reason = self._validate(symbol, action, quantity, requested_price)
        if rejection_reason is not None:
            return self.transition_status(order.order_id, "REJECTED", rejection_reason)

        self.transition_status(order.order_id, "VALIDATED", _REASON_VALIDATED)
        return self.transition_status(order.order_id, "PENDING", _REASON_PENDING)

    def transition_status(self, order_id: int, to_status: str, reason: str) -> Order:
        """Change the status, checked against the status that is stored now.

        Raises:
            ValidationError: unknown order, or a change that ``_ALLOWED_TRANSITIONS`` does not
                list.
        """
        order = self._order_repository.get_by_id(order_id)
        if order is None:
            raise ValidationError(
                f"Order {order_id} not found",
                details={"order_id": order_id},
            )

        allowed = _ALLOWED_TRANSITIONS.get(order.status, frozenset())
        if to_status not in allowed:
            raise ValidationError(
                f"Illegal order status transition: '{order.status}' -> '{to_status}'",
                details={
                    "order_id": order_id,
                    "from_status": order.status,
                    "to_status": to_status,
                },
            )

        self._order_repository.update_status(order_id, to_status, reason)
        return self._order_repository.get_by_id(order_id)

    @staticmethod
    def _validate(
        symbol: str,
        action: str,
        quantity: float,
        requested_price: float,
    ) -> Optional[str]:
        """The reason code of the first problem, ``None`` if the order is well formed."""
        if not isinstance(symbol, str) or not symbol.strip():
            return REASON_INVALID_SYMBOL

        if action not in _VALID_ACTIONS:
            return REASON_INVALID_ACTION

        if not OrderLifecycleService._is_positive_number(quantity):
            return REASON_INVALID_QUANTITY

        if not OrderLifecycleService._is_positive_number(requested_price):
            return REASON_INVALID_PRICE

        return None

    @staticmethod
    def _is_positive_number(value: object) -> bool:
        """``bool`` is excluded because it is an ``int`` in Python."""
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0