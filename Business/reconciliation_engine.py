"""ReconciliationEngine: do the stored orders, trades, cash and positions of an account agree?

It only reports. It never writes and never repairs. What it cannot check is listed in
``not_verifiable``, for example cash without a known starting amount.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from Database.models import Trade
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.position_repository import PositionRepository
from Repository.persistence.trade_repository import TradeRepository

_BUY = "BUY"
_SELL = "SELL"

_STATUS_FILLED = "FILLED"
_STATUS_OPEN = "open"
_STATUS_CLOSED = "closed"

#: Allowed difference for float noise, absolute, in shares or account currency. Too small for large
#: amounts: near 100 million rupiah one float step is 1.5e-8, so a cash replay with fractional
#: prices can report a false mismatch.
_EPSILON = 1e-9

NOT_VERIFIABLE_CASH_HISTORY = (
    "Trade<->Cash full-history reconciliation: NOT VERIFIABLE WITH CURRENT "
    "PERSISTED STATE -- no persisted starting-cash/cash-history table exists "
    "in this codebase to anchor a replay (Account.cash is a single mutable "
    "current value with no audit trail). Pass starting_cash explicitly "
    "(e.g. the account's cash immediately after creation, before any trade) "
    "to verify against a known anchor."
)
NOT_VERIFIABLE_PORTFOLIO_VALUATION = (
    "Portfolio equity/valuation (mark-to-market): NOT VERIFIABLE WITH "
    "CURRENT PERSISTED STATE -- no PortfolioSnapshot exists (Activation 3.9 "
    "STEP 1 audit sec. 5, confirmed GAP) and no market-price source is wired "
    "to this engine. Account.equity/buying_power are pass-through-only and "
    "are never recomputed anywhere in this codebase (see "
    "Business.account_balance_service module docstring)."
)


@dataclass
class ReconciliationResult:
    """``violations`` lists what disagrees. ``not_verifiable`` lists what could not be checked and
    does not make the account inconsistent.
    """

    consistent: bool
    violations: List[str] = field(default_factory=list)
    not_verifiable: List[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "CONSISTENT" if self.consistent else "INCONSISTENT"


class ReconciliationEngine:
    """Replays the trades of one account and compares the outcome with what is stored."""

    def __init__(
        self,
        order_repository: OrderRepository,
        trade_repository: TradeRepository,
        account_repository: AccountRepository,
        position_repository: PositionRepository,
    ) -> None:
        self._order_repository = order_repository
        self._trade_repository = trade_repository
        self._account_repository = account_repository
        self._position_repository = position_repository

    def reconcile_account(
        self, account_id: str, starting_cash: Optional[float] = None
    ) -> ReconciliationResult:
        """Run all checks for one account.

        * Every FILLED order has exactly one trade with the same price, quantity and time, and no
          other order has a trade.
        * The trades, replayed from ``starting_cash``, lead to the stored cash.
        * The trades of each symbol lead to its latest stored position.
        * Cash and quantities are not negative, and the status of a position fits its quantity.

        Args:
            starting_cash: cash of the account before its first trade. Without it the cash check
                is skipped and reported in ``not_verifiable``. Never derive it from the current
                cash: the check would then always pass.
        """
        violations: List[str] = []
        not_verifiable: List[str] = []

        account = self._account_repository.get_by_id(account_id)
        if account is None:
            return ReconciliationResult(
                consistent=False,
                violations=[f"account '{account_id}' does not exist"],
            )

        orders = self._order_repository.list_by_account(account_id)
        trades = self._trade_repository.list_by_account(account_id)
        positions = self._position_repository.list_by_account(account_id)

        self._check_order_trade(orders, trades, violations)
        self._check_trade_cash(account_id, account.cash, trades, starting_cash, violations, not_verifiable)
        self._check_trade_position(trades, positions, violations)
        self._check_portfolio_state(account_id, account.cash, positions, violations, not_verifiable)

        return ReconciliationResult(
            consistent=len(violations) == 0,
            violations=violations,
            not_verifiable=not_verifiable,
        )

    # -- orders and trades --

    @staticmethod
    def _check_order_trade(orders, trades, violations: List[str]) -> None:
        trades_by_order: Dict[int, List[Trade]] = {}
        for trade in trades:
            trades_by_order.setdefault(trade.order_id, []).append(trade)

        for order in orders:
            order_trades = trades_by_order.get(order.order_id, [])
            if order.status == _STATUS_FILLED:
                if len(order_trades) != 1:
                    violations.append(
                        f"order {order.order_id} status FILLED but has "
                        f"{len(order_trades)} trade(s) (expected exactly 1)"
                    )
                    continue
                trade = order_trades[0]
                if order.filled_price != trade.fill_price:
                    violations.append(
                        f"order {order.order_id} filled_price {order.filled_price!r} "
                        f"!= trade {trade.trade_id} fill_price {trade.fill_price!r}"
                    )
                if order.filled_quantity != trade.quantity:
                    violations.append(
                        f"order {order.order_id} filled_quantity {order.filled_quantity!r} "
                        f"!= trade {trade.trade_id} quantity {trade.quantity!r}"
                    )
                if order.filled_at != trade.executed_at:
                    violations.append(
                        f"order {order.order_id} filled_at {order.filled_at!r} "
                        f"!= trade {trade.trade_id} executed_at {trade.executed_at!r}"
                    )
            else:
                if order_trades:
                    violations.append(
                        f"order {order.order_id} status '{order.status}' (non-FILLED) "
                        f"unexpectedly has {len(order_trades)} trade(s)"
                    )

    # -- trades and cash --

    @staticmethod
    def _check_trade_cash(
        account_id: str,
        current_cash: float,
        trades: List[Trade],
        starting_cash: Optional[float],
        violations: List[str],
        not_verifiable: List[str],
    ) -> None:
        if starting_cash is None:
            not_verifiable.append(NOT_VERIFIABLE_CASH_HISTORY)
            return

        expected_cash = starting_cash
        for trade in sorted(trades, key=lambda t: t.trade_id):
            gross_value = trade.quantity * trade.fill_price
            if trade.action == _BUY:
                expected_cash -= gross_value + trade.fee + trade.tax
            elif trade.action == _SELL:
                expected_cash += gross_value - trade.fee - trade.tax
            else:
                violations.append(
                    f"trade {trade.trade_id} has unrecognized action '{trade.action}'"
                )

        if abs(expected_cash - current_cash) > _EPSILON:
            violations.append(
                f"account {account_id} cash {current_cash!r} != expected {expected_cash!r} "
                f"(replayed from starting_cash {starting_cash!r} over {len(trades)} trade(s))"
            )

    # -- trades and positions --

    @staticmethod
    def _check_trade_position(
        trades: List[Trade], positions, violations: List[str]
    ) -> None:
        symbols = sorted({t.symbol for t in trades} | {p.symbol for p in positions})
        for symbol in symbols:
            symbol_trades = sorted(
                (t for t in trades if t.symbol == symbol), key=lambda t: t.trade_id
            )
            replayed = _replay_position(symbol_trades, violations)
            symbol_positions = [p for p in positions if p.symbol == symbol]

            if not symbol_positions:
                if replayed is not None:
                    violations.append(
                        f"symbol {symbol}: trade history implies a position but none is persisted"
                    )
                continue

            # A symbol gets a new row each time it is bought again after a full sale, so the highest
            # id is the open position or the one closed last.
            current = max(symbol_positions, key=lambda p: p.position_id)

            if replayed is None:
                violations.append(
                    f"symbol {symbol}: position {current.position_id} is persisted but no trades exist for it"
                )
                continue

            if not _close(current.quantity, replayed["quantity"]):
                violations.append(
                    f"symbol {symbol} position {current.position_id}: quantity "
                    f"{current.quantity!r} != replayed {replayed['quantity']!r}"
                )
            if not _close(current.average_price, replayed["average_price"]):
                violations.append(
                    f"symbol {symbol} position {current.position_id}: average_price "
                    f"{current.average_price!r} != replayed {replayed['average_price']!r}"
                )
            if not _close(current.realized_pnl, replayed["realized_pnl"]):
                violations.append(
                    f"symbol {symbol} position {current.position_id}: realized_pnl "
                    f"{current.realized_pnl!r} != replayed {replayed['realized_pnl']!r}"
                )
            if not _close(current.buy_fee_accumulated, replayed["buy_fee_accumulated"]):
                violations.append(
                    f"symbol {symbol} position {current.position_id}: buy_fee_accumulated "
                    f"{current.buy_fee_accumulated!r} != replayed {replayed['buy_fee_accumulated']!r}"
                )
            if current.status != replayed["status"]:
                violations.append(
                    f"symbol {symbol} position {current.position_id}: status "
                    f"'{current.status}' != replayed '{replayed['status']}'"
                )

    # -- state of the account --

    @staticmethod
    def _check_portfolio_state(
        account_id: str,
        cash: float,
        positions,
        violations: List[str],
        not_verifiable: List[str],
    ) -> None:
        if cash < 0:
            violations.append(f"account {account_id} cash {cash!r} is negative")

        for position in positions:
            if position.quantity < 0:
                violations.append(
                    f"position {position.position_id} quantity {position.quantity!r} is negative"
                )
            if _close(position.quantity, 0.0) and position.status != _STATUS_CLOSED:
                violations.append(
                    f"position {position.position_id} quantity is 0 but status is "
                    f"'{position.status}', expected '{_STATUS_CLOSED}'"
                )
            if position.quantity > 0.0 and position.status != _STATUS_OPEN:
                violations.append(
                    f"position {position.position_id} quantity is {position.quantity!r} "
                    f"but status is '{position.status}', expected '{_STATUS_OPEN}'"
                )

        not_verifiable.append(NOT_VERIFIABLE_PORTFOLIO_VALUATION)


def _close(a: float, b: float, epsilon: float = _EPSILON) -> bool:
    return abs(a - b) <= epsilon

def _replay_position(symbol_trades: List[Trade], violations: List[str]) -> Optional[dict]:
    """The position these trades (oldest first, one symbol) should have led to,
    by the rules of ``PositionManager``; ``None`` if they never opened one."""
    state: Optional[dict] = None
    for trade in symbol_trades:
        if trade.action not in (_BUY, _SELL):
            violations.append(f"trade {trade.trade_id} has unrecognized action '{trade.action}'")
            continue
        is_open = state is not None and state["status"] == _STATUS_OPEN
        if trade.action == _BUY and not is_open:
            state = {
                "quantity": trade.quantity,
                "average_price": trade.fill_price,
                "realized_pnl": 0.0,
                "status": _STATUS_OPEN,
                "buy_fee_accumulated": trade.fee,
            }
        elif trade.action == _BUY:
            quantity = state["quantity"] + trade.quantity
            state["average_price"] = (
                state["quantity"] * state["average_price"] + trade.quantity * trade.fill_price
            ) / quantity
            state["quantity"] = quantity
            state["buy_fee_accumulated"] += trade.fee
        elif not is_open:
            violations.append(
                f"trade {trade.trade_id} SELLs {trade.symbol} with no open position replayed from trade history so far"
            )
        elif trade.quantity > state["quantity"]:
            violations.append(
                f"trade {trade.trade_id} SELLs {trade.quantity} of {trade.symbol}, "
                f"exceeding the {state['quantity']!r} replayed as held"
            )
        else:
            quantity = state["quantity"] - trade.quantity
            gain = (trade.fill_price - state["average_price"]) * trade.quantity
            state["realized_pnl"] += gain - trade.fee - trade.tax
            state["buy_fee_accumulated"] *= quantity / state["quantity"]
            state["quantity"] = quantity
            state["status"] = _STATUS_CLOSED if quantity == 0.0 else _STATUS_OPEN
    return state
