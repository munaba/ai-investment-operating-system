"""Single source of truth for request-level default values.

``StockService`` and ``NewsService`` use them when a request names no value.
"""

from __future__ import annotations

#: Default ticker symbol, used when no ticker is supplied.
DEFAULT_TICKER: str = "BBCA.JK"

#: Default lookback period for OHLCV history requests (yfinance ``period``).
DEFAULT_PERIOD: str = "6mo"

#: Default bar interval for OHLCV history requests (yfinance ``interval``).
DEFAULT_INTERVAL: str = "1d"

#: Default maximum number of news items to fetch.
DEFAULT_MAX_NEWS: int = 10
