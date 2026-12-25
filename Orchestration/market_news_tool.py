"""MarketNewsTool: labels headlines positive, negative or neutral by counting keywords.

Headlines in the parameters win; without any, they are fetched from Yahoo through
``NewsService``. The Tool never raises. A failed fetch looks the same as no news: ``neutral``.
"""

from __future__ import annotations

from typing import Any, Mapping, Tuple

from Core.market_config import resolve_provider_symbol
from Orchestration.base_tool import BaseTool
from Orchestration.tool_result import ToolResult
from Services.news_service import NewsService
from Services.service_context import ServiceContext

# The symbol shown when none was given. It is never looked up.
_UNKNOWN_SYMBOL = "UNKNOWN"


def _fetch_real_headlines(symbol: str) -> Tuple[str, ...]:
    """Return the headline titles for ``symbol``, or an empty tuple after any failure."""
    try:
        # Yahoo knows IDX stocks with a .JK suffix.
        provider_symbol = resolve_provider_symbol(symbol)
        service = NewsService()
        context = ServiceContext(
            agent_name="market_news_tool",
            provider_name="market_news_tool",
            request_id="market_news_tool",
            user_input="",
            metadata={"ticker": provider_symbol},
        )
        result = service.execute(context)
        if not result.success or not isinstance(result.data, dict):
            return ()
        news_items = result.data.get("news")
        if not isinstance(news_items, list):
            return ()
        return tuple(
            str(item.get("title"))
            for item in news_items
            if isinstance(item, dict) and item.get("title")
        )
    except Exception:  # noqa: BLE001 - never raise from this best-effort lookup
        return ()

# English only. Matched as whole words, in lower case.
_POSITIVE_KEYWORDS = frozenset(
    {
        "beats", "beat", "surge", "surges", "rally", "rallies",
        "growth", "profit", "profits", "upgrade", "upgrades",
        "record", "strong", "gain", "gains", "outperform",
        "outperforms", "bullish", "expansion", "raises", "raised",
        "soars", "soar", "jumps", "jump", "rebound", "rebounds",
        "boost", "boosts", "win", "wins", "recovery",
    }
)

_NEGATIVE_KEYWORDS = frozenset(
    {
        "miss", "misses", "plunge", "plunges", "crash", "crashes",
        "loss", "losses", "downgrade", "downgrades", "decline",
        "declines", "weak", "drop", "drops", "recall", "recalls",
        "lawsuit", "lawsuits", "bearish", "cuts", "cut", "slump",
        "slumps", "falls", "fall", "warns", "warning", "layoffs",
        "layoff", "fraud", "probe", "investigation",
    }
)


def _extract_parameters(context: Any) -> Mapping[str, Any]:
    """Return ``context.parameters``, or an empty dict if that is not a mapping."""
    parameters = getattr(context, "parameters", None)
    if isinstance(parameters, Mapping):
        return parameters
    return {}


def _extract_symbol(parameters: Mapping[str, Any]) -> str:
    symbol = parameters.get("symbol", "UNKNOWN")
    if isinstance(symbol, str) and symbol:
        return symbol
    return "UNKNOWN"


def _extract_headlines(parameters: Mapping[str, Any]) -> Tuple[str, ...]:
    """Return the headlines as a tuple. A single str is one headline."""
    raw = parameters.get("headlines", ())
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        return tuple(str(item) for item in raw)
    return ()


def _classify_headline(headline: str) -> Tuple[str, int, int]:
    """Return ``(label, positive_hits, negative_hits)``. Equal counts mean ``neutral``."""
    words = "".join(ch if ch.isalnum() else " " for ch in headline.lower()).split()
    positive_hits = sum(1 for word in words if word in _POSITIVE_KEYWORDS)
    negative_hits = sum(1 for word in words if word in _NEGATIVE_KEYWORDS)

    if positive_hits > negative_hits:
        label = "positive"
    elif negative_hits > positive_hits:
        label = "negative"
    else:
        label = "neutral"

    return label, positive_hits, negative_hits


class MarketNewsTool(BaseTool):
    """Headline sentiment from two fixed keyword lists."""

    @property
    def name(self) -> str:
        return "market_news"

    @property
    def description(self) -> str:
        return "Retrieve market news."

    def execute(self, context: Any) -> ToolResult:
        """Read ``symbol`` and ``headlines`` from ``context.parameters`` and label each headline.

        ``overall_sentiment`` is the most common label; a tie for the lead is ``neutral``.
        ``sentiment_score`` is the number of positive headlines minus the negative ones.
        ``success`` is always True.
        """
        parameters = _extract_parameters(context)
        symbol = _extract_symbol(parameters)
        headlines = _extract_headlines(parameters)

        # Headlines from the caller always win.
        if not headlines and symbol != _UNKNOWN_SYMBOL:
            headlines = _fetch_real_headlines(symbol)

        classified = []
        positive_count = 0
        negative_count = 0
        neutral_count = 0

        for headline in headlines:
            label, positive_hits, negative_hits = _classify_headline(headline)
            classified.append(
                {
                    "headline": headline,
                    "sentiment": label,
                    "positive_matches": positive_hits,
                    "negative_matches": negative_hits,
                }
            )
            if label == "positive":
                positive_count += 1
            elif label == "negative":
                negative_count += 1
            else:
                neutral_count += 1

        if positive_count > negative_count and positive_count > neutral_count:
            overall_sentiment = "positive"
        elif negative_count > positive_count and negative_count > neutral_count:
            overall_sentiment = "negative"
        else:
            overall_sentiment = "neutral"

        output = {
            "symbol": symbol,
            "headline_count": len(headlines),
            "headlines": tuple(classified),
            "overall_sentiment": overall_sentiment,
            "sentiment_score": positive_count - negative_count,
        }

        return ToolResult(
            success=True,
            output=output,
            error=None,
            metadata={},
        )
