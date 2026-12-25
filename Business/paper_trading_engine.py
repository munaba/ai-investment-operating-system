"""PaperTradingEngine: one simulated IDX order, from the checks to the trade.

``submit_order`` first runs every pre-trade gate. They only read, so a refused
order leaves no trace. Then it writes, in this order: the order, the trade,
the cash, the position and the idempotency key. Everything after the order is
one transaction: either all of it is stored or none of it, and the order is
marked REJECTED.

There is no broker. A "trade" is a row in the local database.
"""

from __future__ import annotations

import math

from Business.account_balance_service import AccountBalanceService, compute_buy_required_cash
from Business.execution_policy_config import ExecutionPolicy, load_execution_policy
from Business.execution_service import ExecutionService
from Business.notification_builder import NotificationBuilder
from Business.notification_dispatcher import NotificationDispatcher
from Business.notification_manager import NotificationManager
from Business.order_lifecycle_service import OrderLifecycleService
from Business.position_manager import PositionManager
from Core.exceptions import ValidationError
from Core.logger import get_logger
from Database.models import Trade
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.order_approval_repository import OrderApprovalRepository
from Repository.persistence.order_idempotency_repository import OrderIdempotencyRepository
from Repository.persistence.position_repository import PositionRepository

logger = get_logger(__name__)

_BUY = "BUY"
_SELL = "SELL"
_MARKET = "idx"

#: Machine-readable reasons, in the order of the gates (``exc.details["reason"]``).
PRETRADE_REASON_ACCOUNT_NOT_FOUND = "ACCOUNT_NOT_FOUND"
PRETRADE_REASON_EVIDENCE_MISSING = "EVIDENCE_MISSING"
PRETRADE_REASON_APPROVAL_MISSING = "APPROVAL_MISSING"
PRETRADE_REASON_INVALID_SYMBOL = "INVALID_SYMBOL"
PRETRADE_REASON_INVALID_QUANTITY = "INVALID_QUANTITY"
PRETRADE_REASON_INVALID_LOT_SIZE = "INVALID_LOT_SIZE"
PRETRADE_REASON_INVALID_PRICE = "INVALID_PRICE"
PRETRADE_REASON_INSUFFICIENT_CASH = "INSUFFICIENT_CASH"
PRETRADE_REASON_INSUFFICIENT_POSITION = "INSUFFICIENT_POSITION"
PRETRADE_REASON_DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
PRETRADE_REASON_RISK_LIMIT_EXCEEDED = "RISK_LIMIT_EXCEEDED"
PRETRADE_REASON_KILL_SWITCH_ENGAGED = "KILL_SWITCH_ENGAGED"
PRETRADE_REASON_MARKET_KILL_SWITCH_ENGAGED = "MARKET_KILL_SWITCH_ENGAGED"
PRETRADE_REASON_SYMBOL_KILL_SWITCH_ENGAGED = "SYMBOL_KILL_SWITCH_ENGAGED"
PRETRADE_REASON_DAILY_LOSS_LIMIT_EXCEEDED = "DAILY_LOSS_LIMIT_EXCEEDED"
PRETRADE_REASON_MAX_POSITION_VALUE_EXCEEDED = "MAX_POSITION_VALUE_EXCEEDED"

PRETRADE_REJECTION_REASONS: tuple[str, ...] = (
    PRETRADE_REASON_ACCOUNT_NOT_FOUND,
    PRETRADE_REASON_EVIDENCE_MISSING,
    PRETRADE_REASON_APPROVAL_MISSING,
    PRETRADE_REASON_INVALID_SYMBOL,
    PRETRADE_REASON_INVALID_QUANTITY,
    PRETRADE_REASON_INVALID_LOT_SIZE,
    PRETRADE_REASON_INVALID_PRICE,
    PRETRADE_REASON_INSUFFICIENT_CASH,
    PRETRADE_REASON_INSUFFICIENT_POSITION,
    PRETRADE_REASON_DUPLICATE_REQUEST,
    PRETRADE_REASON_RISK_LIMIT_EXCEEDED,
    PRETRADE_REASON_KILL_SWITCH_ENGAGED,
    PRETRADE_REASON_MARKET_KILL_SWITCH_ENGAGED,
    PRETRADE_REASON_SYMBOL_KILL_SWITCH_ENGAGED,
    PRETRADE_REASON_DAILY_LOSS_LIMIT_EXCEEDED,
    PRETRADE_REASON_MAX_POSITION_VALUE_EXCEEDED,
)


def _refuse(reason: str, message: str, **details: object) -> ValidationError:
    return ValidationError(message, details={"reason": reason, **details})


def _is_positive_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


class PaperTradingEngine:
    """The only entry point that stores simulated trades.

    ``halted_markets``, ``halted_symbols``, ``max_daily_loss`` and
    ``max_position_value`` are off when ``None`` or empty. The limits only stop
    orders that add exposure: closing a position is always allowed.
    """

    def __init__(
        self,
        order_lifecycle_service: OrderLifecycleService,
        execution_service: ExecutionService,
        account_repository: AccountRepository,
        position_repository: PositionRepository,
        order_idempotency_repository: OrderIdempotencyRepository,
        kill_switch_engaged: bool,
        max_order_value: float,
        execution_policy: ExecutionPolicy | None = None,
        account_balance_service: AccountBalanceService | None = None,
        position_manager: PositionManager | None = None,
        notification_builder: NotificationBuilder | None = None,
        notification_manager: NotificationManager | None = None,
        order_approval_repository: OrderApprovalRepository | None = None,
        halted_markets: frozenset[str] | None = None,
        halted_symbols: frozenset[str] | None = None,
        max_daily_loss: float | None = None,
        max_position_value: float | None = None,
    ) -> None:
        self._order_lifecycle_service = order_lifecycle_service
        self._execution_service = execution_service
        self._account_repository = account_repository
        self._position_repository = position_repository
        self._order_idempotency_repository = order_idempotency_repository
        self._kill_switch_engaged = kill_switch_engaged
        self._max_order_value = max_order_value
        self._execution_policy = execution_policy or load_execution_policy()
        self._account_balance_service = account_balance_service or AccountBalanceService(account_repository)
        self._position_manager = position_manager or PositionManager(position_repository)
        self._notification_builder = notification_builder or NotificationBuilder()
        self._notification_manager = notification_manager or NotificationManager(NotificationDispatcher(channels=[]))
        self._order_approval_repository = order_approval_repository
        self._halted_markets = frozenset(m.strip().lower() for m in halted_markets or ())
        self._halted_symbols = frozenset(s.strip().upper() for s in halted_symbols or ())
        self._max_daily_loss = max_daily_loss
        self._max_position_value = max_position_value

    def submit_order(
        self,
        account_id: str,
        symbol: str,
        action: str,
        quantity: float,
        requested_price: float,
        executed_at: str,
        signal_evidence: object,
        user_approval: bool,
        idempotency_key: str,
        stop_loss: float | None = None,
    ) -> Trade:
        """Check, store and return one simulated trade.

        ``signal_evidence`` is the scan result behind the order,
        ``user_approval`` must be ``True`` and ``idempotency_key`` may be used
        once. ``stop_loss`` is stored with the position.

        Raises:
            ValidationError: a gate refused the order (nothing was stored,
                ``details["reason"]`` says which one), or storing it failed
                (the order is REJECTED, nothing else changed).
        """
        self._check(account_id, symbol, action, quantity, requested_price, signal_evidence, user_approval,
                    idempotency_key)

        order = self._order_lifecycle_service.create_order(
            account_id=account_id,
            symbol=symbol,
            action=action,
            quantity=quantity,
            requested_price=requested_price,
            analysis_snapshot_id=getattr(signal_evidence, "snapshot_id", None),
        )
        if order.status != "PENDING":
            raise ValidationError(
                f"Order is not executable: order {order.order_id} has status '{order.status}', expected 'PENDING'",
                details={"order_id": order.order_id, "status": order.status},
            )

        try:
            with self._order_idempotency_repository.transaction():
                trade = self._execution_service.execute_order(order.order_id, executed_at)
                self._account_balance_service.apply_trade(trade)
                position = self._position_manager.apply_trade(trade)
                if stop_loss is not None:
                    self._position_manager.set_stop_loss_take_profit(
                        position.position_id, stop_loss=stop_loss, take_profit=position.take_profit
                    )
                self._order_idempotency_repository.create(
                    idempotency_key=idempotency_key,
                    account_id=account_id,
                    order_id=trade.order_id,
                    trade_id=trade.trade_id,
                )
        except Exception as exc:
            self._order_lifecycle_service.transition_status(order.order_id, "REJECTED", str(exc))
            raise

        self._after_trade(trade, user_approval)
        return trade

    def _after_trade(self, trade: Trade, user_approval: bool) -> None:
        """Approval record and notification. The trade is stored by now, so a
        failure here is logged and never undoes it."""
        where = f"trade_id={trade.trade_id} order_id={trade.order_id} symbol={trade.symbol}"
        if self._order_approval_repository is not None:
            try:
                self._order_approval_repository.create(
                    order_id=trade.order_id, trade_id=trade.trade_id, account_id=trade.account_id,
                    approved=user_approval,
                )
            except Exception:  # noqa: BLE001
                logger.error("order_approvals record failed for %s; the trade stays", where, exc_info=True)
        try:
            self._notification_manager.notify(self._notification_builder.build_order_executed(trade))
        except Exception:  # noqa: BLE001
            logger.error("ORDER_EXECUTED notification failed for %s; the trade stays", where, exc_info=True)

    def _check(
        self,
        account_id: str,
        symbol: str,
        action: str,
        quantity: float,
        requested_price: float,
        signal_evidence: object,
        user_approval: bool,
        idempotency_key: str,
    ) -> None:
        """The pre-trade gates. The first one that fails decides the reason."""
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise _refuse(PRETRADE_REASON_ACCOUNT_NOT_FOUND, f"Account '{account_id}' not found", account_id=account_id)
        if not signal_evidence:
            raise _refuse(PRETRADE_REASON_EVIDENCE_MISSING, "signal_evidence is required and must be truthy",
                          account_id=account_id)
        if user_approval is not True:
            raise _refuse(PRETRADE_REASON_APPROVAL_MISSING, "user_approval is required and must be True",
                          account_id=account_id)
        if not isinstance(symbol, str) or not symbol.strip():
            raise _refuse(PRETRADE_REASON_INVALID_SYMBOL, f"Invalid symbol: {symbol!r}", symbol=symbol)
        if not _is_positive_number(quantity):
            raise _refuse(PRETRADE_REASON_INVALID_QUANTITY, f"Invalid quantity: {quantity!r}", quantity=quantity)
        lot_size = self._execution_policy.lot_size
        if quantity % lot_size != 0:
            raise _refuse(
                PRETRADE_REASON_INVALID_LOT_SIZE,
                f"Quantity {quantity} is not a multiple of the IDX lot size ({lot_size} shares)",
                quantity=quantity, lot_size=lot_size,
            )
        if not _is_positive_number(requested_price):
            raise _refuse(PRETRADE_REASON_INVALID_PRICE, f"Invalid requested_price: {requested_price!r}",
                          requested_price=requested_price)

        order_value = quantity * requested_price
        position = self._position_repository.get_open_position(account_id, symbol)
        held = position.quantity if position is not None else 0.0
        if action == _BUY:
            fee, tax = self._execution_policy.fee_and_tax(_BUY, order_value)
            required_cash = compute_buy_required_cash(order_value, fee, tax)
            if account.cash < required_cash:
                raise _refuse(
                    PRETRADE_REASON_INSUFFICIENT_CASH,
                    f"Insufficient cash: account '{account_id}' has {account.cash}, order requires {required_cash} "
                    f"(gross_value {order_value} + fee {fee} + tax {tax})",
                    account_id=account_id, cash=account.cash, order_value=order_value, fee=fee, tax=tax,
                    required_cash=required_cash,
                )
        if action == _SELL and held < quantity:
            raise _refuse(
                PRETRADE_REASON_INSUFFICIENT_POSITION,
                f"Insufficient position: account '{account_id}' symbol '{symbol}' has {held}, order requests {quantity}",
                account_id=account_id, symbol=symbol, available_quantity=held, requested_quantity=quantity,
            )

        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise _refuse(PRETRADE_REASON_DUPLICATE_REQUEST, f"Invalid idempotency_key: {idempotency_key!r}",
                          idempotency_key=idempotency_key)
        existing = self._order_idempotency_repository.get_by_key(idempotency_key)
        if existing is not None:
            raise _refuse(
                PRETRADE_REASON_DUPLICATE_REQUEST,
                f"Duplicate request: idempotency_key '{idempotency_key}' already used "
                f"(order_id={existing.order_id}, trade_id={existing.trade_id})",
                idempotency_key=idempotency_key, order_id=existing.order_id, trade_id=existing.trade_id,
            )

        self._check_risk(account_id, symbol, action, order_value, (held + quantity) * requested_price)

    def _check_risk(self, account_id: str, symbol: str, action: str, order_value: float, resulting_value: float) -> None:
        """Kill switches stop every order; the limits only stop a BUY."""
        adds_exposure = action == _BUY
        if adds_exposure and order_value > self._max_order_value:
            raise _refuse(
                PRETRADE_REASON_RISK_LIMIT_EXCEEDED,
                f"Order value {order_value} exceeds risk limit {self._max_order_value}",
                order_value=order_value, max_order_value=self._max_order_value,
            )
        if self._kill_switch_engaged:
            raise _refuse(PRETRADE_REASON_KILL_SWITCH_ENGAGED,
                          "Kill switch is engaged: all order submission is blocked")
        if _MARKET in self._halted_markets:
            raise _refuse(PRETRADE_REASON_MARKET_KILL_SWITCH_ENGAGED,
                          f"Market kill switch is engaged for market '{_MARKET}': order submission is blocked",
                          market=_MARKET)
        name = symbol.upper().removesuffix(".JK")
        if name in self._halted_symbols:
            raise _refuse(PRETRADE_REASON_SYMBOL_KILL_SWITCH_ENGAGED,
                          f"Symbol kill switch is engaged for '{name}': order submission is blocked", symbol=name)
        if adds_exposure and self._max_daily_loss is not None:
            # Realized result over all positions of the account, not only today's.
            realized = sum(p.realized_pnl for p in self._position_repository.list_by_account(account_id))
            if realized < 0 and abs(realized) >= self._max_daily_loss:
                raise _refuse(
                    PRETRADE_REASON_DAILY_LOSS_LIMIT_EXCEEDED,
                    f"Daily loss limit exceeded for account '{account_id}': realized loss {abs(realized)} >= limit "
                    f"{self._max_daily_loss}",
                    account_id=account_id, realized_pnl=realized, max_daily_loss=self._max_daily_loss,
                )
        if adds_exposure and self._max_position_value is not None and resulting_value > self._max_position_value:
            raise _refuse(
                PRETRADE_REASON_MAX_POSITION_VALUE_EXCEEDED,
                f"Max position value exceeded for account '{account_id}' symbol '{symbol}': resulting position value "
                f"{resulting_value} exceeds limit {self._max_position_value}",
                account_id=account_id, symbol=symbol, resulting_value=resulting_value,
                max_position_value=self._max_position_value,
            )
