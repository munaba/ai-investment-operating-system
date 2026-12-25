"""MarketFundamentalTool: labels the valuation (from P/E) and quality (from ROE) of a stock.

Numbers in the parameters win; a missing one is fetched from Yahoo through ``StockService``.
The Tool never raises: a number it cannot get gives the label ``unknown``.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from Core.market_config import resolve_provider_symbol
from Orchestration.base_tool import BaseTool
from Orchestration.tool_result import ToolResult
from Services.service_context import ServiceContext
from Services.stock_service import StockService

# The symbol shown when none was given. It is never looked up.
_UNKNOWN_SYMBOL = "UNKNOWN"


def _fetch_real_fundamentals(symbol: str) -> Tuple[Optional[float], Optional[float]]:
    """Return ``(pe_ratio, roe_percent)`` from Yahoo. A number it cannot get is None.

    Yahoo gives ROE as a fraction (0.18 is 18%), so it is turned into a percentage here.
    """
    try:
        # Yahoo knows IDX stocks with a .JK suffix. The output keeps the symbol as it was given.
        provider_symbol = resolve_provider_symbol(symbol)
        service = StockService()
        context = ServiceContext(
            agent_name="market_fundamental_tool",
            provider_name="market_fundamental_tool",
            request_id="market_fundamental_tool",
            user_input="",
            metadata={"ticker": provider_symbol},
        )
        result = service.execute(context)
        if not result.success or not isinstance(result.data, dict):
            return None, None
        pe_ratio = result.data.get("per")
        roe_fraction = result.data.get("roe")
        roe_percent = None
        if isinstance(roe_fraction, (int, float)) and not isinstance(roe_fraction, bool):
            roe_percent = roe_fraction * 100
        return pe_ratio, roe_percent
    except Exception:  # noqa: BLE001 - never raise from this best-effort lookup
        return None, None


class MarketFundamentalTool(BaseTool):
    """Valuation and quality labels from fixed limits."""

    @property
    def name(self) -> str:
        return "market_fundamental"

    @property
    def description(self) -> str:
        return "Retrieve market fundamental information."

    def execute(self, context: Any) -> ToolResult:
        """Read ``symbol``, ``pe_ratio`` and ``roe`` (in percent) from ``context.parameters``.

        ``valuation`` is ``undervalued`` below a P/E of 15, ``fair`` up to and including 25 and
        ``overvalued`` above that. A negative P/E (a loss) therefore also counts as ``undervalued``.
        ``quality`` is ``strong`` from an ROE of 15 percent, else ``weak``.
        ``success`` is always True.
        """
        parameters = getattr(context, "parameters", None)
        if not isinstance(parameters, Mapping):
            parameters = {}

        symbol = parameters.get("symbol", "UNKNOWN")
        if not isinstance(symbol, str) or not symbol:
            symbol = "UNKNOWN"

        pe_ratio = parameters.get("pe_ratio")
        roe = parameters.get("roe")

        pe_is_valid = isinstance(pe_ratio, (int, float)) and not isinstance(pe_ratio, bool)
        roe_is_valid = isinstance(roe, (int, float)) and not isinstance(roe, bool)

        # Fetch only if a number is missing. A valid number from the caller always wins.
        if not (pe_is_valid and roe_is_valid) and symbol != _UNKNOWN_SYMBOL:
            real_pe_ratio, real_roe = _fetch_real_fundamentals(symbol)
            if not pe_is_valid:
                pe_ratio = real_pe_ratio
                pe_is_valid = isinstance(pe_ratio, (int, float)) and not isinstance(pe_ratio, bool)
            if not roe_is_valid:
                roe = real_roe
                roe_is_valid = isinstance(roe, (int, float)) and not isinstance(roe, bool)

        if pe_is_valid:
            if pe_ratio < 15:
                valuation = "undervalued"
            elif pe_ratio <= 25:
                valuation = "fair"
            else:
                valuation = "overvalued"
        else:
            valuation = "unknown"

        if roe_is_valid:
            if roe >= 15:
                quality = "strong"
            else:
                quality = "weak"
        else:
            quality = "unknown"

        return ToolResult(
            success=True,
            output={
                "symbol": symbol,
                "valuation": valuation,
                "quality": quality,
            },
            error=None,
            metadata={},
        )
