"""Values that ``StockService`` and ``NewsService`` use when a request names none."""

from __future__ import annotations

DEFAULT_TICKER: str = "BBCA.JK"

#: How far back price history goes (yfinance ``period``).
DEFAULT_PERIOD: str = "6mo"

#: Bar size (yfinance ``interval``).
DEFAULT_INTERVAL: str = "1d"

DEFAULT_MAX_NEWS: int = 10
