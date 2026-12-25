"""UnrealizedPnLEngine: what an open position would gain or lose at the current price."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from Core.exceptions import ValidationError
from Database.models import Position
from Orchestration.market_price_tool import MarketPriceTool
from Orchestration.tool_context import ToolContext


@dataclass
class UnrealizedPnLResult:
    """One position valued at ``market_price``. Computed on demand, never stored."""

    position_id: int
    account_id: str
    symbol: str
    quantity: float
    average_price: float
    market_price: float
    market_timestamp: str
    unrealized_pnl: float


class UnrealizedPnLEngine:
    """The only place that computes ``unrealized_pnl``. Reads, never writes."""

    def __init__(self, market_price_tool: MarketPriceTool) -> None:
        self._market_price_tool = market_price_tool

    def calculate(self, position: Position) -> UnrealizedPnLResult:
        """Value ``position`` at the current market price.

        Raises:
            ValidationError: no current price. A missing price is never
                replaced by an old or invented one.
        """
        output = self._market_price_tool.execute(ToolContext(task=None, parameters={"symbol": position.symbol})).output
        price = output.get("price") if isinstance(output, dict) else None
        if not isinstance(price, (int, float)) or isinstance(price, bool):
            raise ValidationError(
                f"Cannot compute unrealized P/L for {position.symbol} "
                f"(account {position.account_id}): no valid current market price available",
                details={
                    "account_id": position.account_id,
                    "symbol": position.symbol,
                    "position_id": position.position_id,
                },
            )
        return UnrealizedPnLResult(
            position_id=position.position_id,
            account_id=position.account_id,
            symbol=position.symbol,
            quantity=position.quantity,
            average_price=position.average_price,
            market_price=price,
            market_timestamp=datetime.now(timezone.utc).isoformat(),
            unrealized_pnl=(price - position.average_price) * position.quantity,
        )
