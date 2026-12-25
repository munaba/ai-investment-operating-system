"""MarketPriceTool: the current price of a stock and whether it rose since the previous close.

Prices in the parameters win; a missing one is fetched from Yahoo through ``StockService``.
The Tool never raises: without both prices, price is None and trend is ``unknown``.
"""

from __future__ import annotations

from math import isfinite
from numbers import Real
from typing import Any, Mapping, Optional, Tuple

from Core.market_config import resolve_provider_symbol
from Orchestration.base_tool import BaseTool
from Orchestration.tool_result import ToolResult
from Services.service_context import ServiceContext
from Services.stock_service import StockService

# The symbol shown when none was given. It is never looked up.
_UNKNOWN_SYMBOL = "UNKNOWN"


def _fetch_real_prices(symbol: str) -> Tuple[Optional[float], Optional[float]]:
    """Return the two newest usable closes as ``(current, previous)``. A missing one is None."""
    try:
        # Yahoo knows IDX stocks with a .JK suffix. The output keeps the symbol as it was given.
        provider_symbol = resolve_provider_symbol(symbol)
        service = StockService()
        context = ServiceContext(
            agent_name="market_price_tool",
            provider_name="market_price_tool",
            request_id="market_price_tool",
            user_input="",
            metadata={"ticker": provider_symbol},
        )
        result = service.execute(context)
        if not result.success or not isinstance(result.data, dict):
            return None, None
        history = result.data.get("history")
        if not isinstance(history, list):
            return None, None

        # Yahoo can return NaN as the close of the running day. Skip it, or a good history
        # would count as missing data.
        valid_closes = []
        for record in reversed(history):
            if not isinstance(record, dict):
                continue
            close = record.get("Close")
            if isinstance(close, Real) and not isinstance(close, bool):
                try:
                    numeric_close = float(close)
                except (TypeError, ValueError):
                    continue
                if isfinite(numeric_close):
                    valid_closes.append(numeric_close)
                    if len(valid_closes) == 2:
                        break

        if not valid_closes:
            return None, None
        current_price = valid_closes[0]
        previous_price = valid_closes[1] if len(valid_closes) >= 2 else None
        return current_price, previous_price
    except Exception:  # noqa: BLE001 - never raise from this best-effort lookup
        return None, None


class MarketPriceTool(BaseTool):
    """Price and trend of one symbol."""

    @property
    def name(self) -> str:
        return "market_price"

    @property
    def description(self) -> str:
        return "Retrieve market price information."

    def execute(self, context: Any) -> ToolResult:
        """Read ``symbol``, ``current_price`` and ``previous_price`` from ``context.parameters``.

        ``trend`` is ``bullish`` if the price rose, ``bearish`` if it fell, else ``neutral``.
        A stock with only one usable close also gets price None. ``success`` is always True.
        """
        parameters = getattr(context, "parameters", None)
        if not isinstance(parameters, Mapping):
            parameters = {}

        symbol = parameters.get("symbol", "UNKNOWN")
        if not isinstance(symbol, str) or not symbol:
            symbol = "UNKNOWN"

        current_price = parameters.get("current_price")
        previous_price = parameters.get("previous_price")

        current_is_valid = isinstance(current_price, (int, float)) and not isinstance(current_price, bool)
        previous_is_valid = isinstance(previous_price, (int, float)) and not isinstance(previous_price, bool)

        # Fetch only if a price is missing. A valid price from the caller always wins.
        if not (current_is_valid and previous_is_valid) and symbol != _UNKNOWN_SYMBOL:
            real_current, real_previous = _fetch_real_prices(symbol)
            if not current_is_valid:
                current_price = real_current
                current_is_valid = isinstance(current_price, (int, float)) and not isinstance(current_price, bool)
            if not previous_is_valid:
                previous_price = real_previous
                previous_is_valid = isinstance(previous_price, (int, float)) and not isinstance(previous_price, bool)

        if current_is_valid and previous_is_valid:
            price = current_price
            if current_price > previous_price:
                trend = "bullish"
            elif current_price < previous_price:
                trend = "bearish"
            else:
                trend = "neutral"
        else:
            price = None
            trend = "unknown"

        return ToolResult(
            success=True,
            output={
                "symbol": symbol,
                "price": price,
                "trend": trend,
            },
            error=None,
            metadata={},
        )
