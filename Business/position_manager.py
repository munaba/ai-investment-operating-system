"""PositionManager: turns a trade into the position it opens, enlarges,
reduces or closes. Long positions only: IDX paper trading has no short selling.
"""

from __future__ import annotations

from Core.exceptions import ValidationError
from Database.models import Position, Trade
from Repository.persistence.position_repository import PositionRepository

_VALID_ACTIONS = ("BUY", "SELL")
_STATUS_OPEN = "open"
_STATUS_CLOSED = "closed"


class PositionManager:
    """Keeps the average price, the realized result and the status of positions."""

    def __init__(self, position_repository: PositionRepository) -> None:
        self._position_repository = position_repository

    def apply_trade(self, trade: Trade) -> Position:
        """Store the effect of ``trade`` and return the position.

        Raises:
            ValidationError: unknown action, or a SELL of more than is held.
        """
        if trade.action not in _VALID_ACTIONS:
            raise ValidationError(
                f"Cannot apply trade {trade.trade_id}: unknown action '{trade.action}'",
                details={"trade_id": trade.trade_id, "action": trade.action},
            )
        position = self._position_repository.get_open_position(trade.account_id, trade.symbol)
        if trade.action == "SELL":
            return self._reduce(position, trade)
        if position is None:
            return self._position_repository.create(
                account_id=trade.account_id,
                symbol=trade.symbol,
                quantity=trade.quantity,
                average_price=trade.fill_price,
                realized_pnl=0.0,
                status=_STATUS_OPEN,
                buy_fee_accumulated=trade.fee,
            )
        quantity = position.quantity + trade.quantity
        return self._update(
            position,
            quantity=quantity,
            average_price=(position.quantity * position.average_price + trade.quantity * trade.fill_price) / quantity,
            buy_fee_accumulated=position.buy_fee_accumulated + trade.fee,
        )

    def _reduce(self, position: Position | None, trade: Trade) -> Position:
        held = position.quantity if position is not None else 0.0
        if position is None or trade.quantity > held:
            raise ValidationError(
                f"Cannot sell {trade.quantity} of {trade.symbol} for account {trade.account_id}: "
                + (f"only {held} held" if position is not None else "no OPEN position"),
                details={"account_id": trade.account_id, "symbol": trade.symbol, "held": held,
                         "trade_quantity": trade.quantity},
            )
        quantity = held - trade.quantity
        gain = (trade.fill_price - position.average_price) * trade.quantity
        return self._update(
            position,
            quantity=quantity,
            realized_pnl=position.realized_pnl + gain - trade.fee - trade.tax,
            status=_STATUS_CLOSED if quantity == 0.0 else _STATUS_OPEN,
            buy_fee_accumulated=position.buy_fee_accumulated * (quantity / held),
        )

    def set_stop_loss_take_profit(
        self, position_id: int, stop_loss: float | None, take_profit: float | None
    ) -> Position:
        """Store the protective prices: the stop below the average price, the
        target above it. ``None`` clears one."""
        position = self._position_repository.get_by_id(position_id)
        if position is None:
            raise ValidationError(
                f"Cannot set stop_loss/take_profit: no position {position_id}", details={"position_id": position_id}
            )
        for name, price, valid in (
            ("stop_loss", stop_loss, stop_loss is None or stop_loss < position.average_price),
            ("take_profit", take_profit, take_profit is None or take_profit > position.average_price),
        ):
            if not valid:
                raise ValidationError(
                    f"{name} {price} is not valid against average_price {position.average_price} "
                    f"for position {position_id}",
                    details={"position_id": position_id, name: price, "average_price": position.average_price},
                )
        return self._update(position, stop_loss=stop_loss, take_profit=take_profit)

    def _update(self, position: Position, **changes: object) -> Position:
        values = {
            name: getattr(position, name)
            for name in ("quantity", "average_price", "realized_pnl", "status", "stop_loss", "take_profit",
                         "buy_fee_accumulated", "direction")
        }
        self._position_repository.update(position_id=position.position_id, **{**values, **changes})
        return self._position_repository.get_by_id(position.position_id)
