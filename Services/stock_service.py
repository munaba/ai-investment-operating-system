"""StockService: price history and company info of one ticker from Yahoo Finance.

``yfinance`` is imported on first use, so this module loads without it.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

from Core.exceptions import RepositoryError
from Core.logger import get_logger
from Core.request_defaults import DEFAULT_INTERVAL, DEFAULT_PERIOD, DEFAULT_TICKER
from Repository.external.stock_data_repository import StockDataRepository
from Services.base_service import BaseService
from Services.service_context import ServiceContext
from Services.service_result import ServiceResult
from Services.metadata_keys import MetadataKeys

logger = get_logger(__name__)

# Yahoo does not always fill the same key. The first key with a value wins.
_PER_INFO_KEYS: Tuple[str, ...] = ("trailingPE", "forwardPE")
_ROE_INFO_KEYS: Tuple[str, ...] = ("returnOnEquity",)
_DIVIDEND_YIELD_INFO_KEYS: Tuple[str, ...] = ("dividendYield", "trailingAnnualDividendYield")


class StockService(BaseService):
    """Fetches OHLCV history and company info of one ticker.

    ``yfinance_module`` replaces the real module in tests. It is ignored when a
    ``stock_repository`` is given.
    """

    def __init__(
        self,
        yfinance_module: Optional[Any] = None,
        stock_repository: Optional[StockDataRepository] = None,
    ) -> None:
        self._yfinance_module: Optional[Any] = yfinance_module
        if stock_repository is not None:
            self._stock_repository = stock_repository
        else:
            self._stock_repository = StockDataRepository(yfinance_module=yfinance_module)

    @property
    def name(self) -> str:
        return "stock_service"

    @property
    def description(self) -> str:
        return "Fetches OHLCV price history, volume, and company info for a stock ticker via yfinance."

    @property
    def category(self) -> str:
        return "market_data"

    def _resolve_yfinance(self) -> Any:
        if self._yfinance_module is not None:
            return self._yfinance_module
        import yfinance as yf  # noqa: PLC0415 - intentionally lazy, see module docstring

        return yf

    @staticmethod
    def _elapsed_ms(started_at: float) -> float:
        """Milliseconds since ``started_at``, a ``time.monotonic()`` reading."""
        return (time.monotonic() - started_at) * 1000

    @staticmethod
    def _extract_latest_close(history_records: List[Dict[str, Any]]) -> Optional[Any]:
        """Return the close of the last record, or None when there is none."""
        if not history_records:
            return None
        return history_records[-1].get("Close")

    @staticmethod
    def _extract_info_metric(info: Optional[Dict[str, Any]], keys: Tuple[str, ...]) -> Optional[Any]:
        """Return the first value in ``info`` that is not None, or None."""
        if not info:
            return None
        for key in keys:
            value = info.get(key)
            if value is not None:
                return value
        return None

    def execute(self, context: ServiceContext) -> ServiceResult:
        """Fetch history and info for ``ticker``, ``period`` and ``interval`` in the metadata.

        Missing keys use ``Core.request_defaults``. Never raises: every error becomes a
        failed result. Missing company info is not an error: ``info``, ``per``, ``roe`` and
        ``dividend_yield`` are None then. ``harga`` is the last close of the history.
        """
        started_at = time.monotonic()
        ticker_symbol = context.get_metadata(MetadataKeys.TICKER, DEFAULT_TICKER)
        period = context.get_metadata(MetadataKeys.PERIOD, DEFAULT_PERIOD)
        interval = context.get_metadata(MetadataKeys.INTERVAL, DEFAULT_INTERVAL)
        request_metadata = {
            MetadataKeys.TICKER: ticker_symbol,
            MetadataKeys.PERIOD: period,
            MetadataKeys.INTERVAL: interval,
        }

        try:
            history = self._stock_repository.get_history(ticker_symbol, period, interval)
        except RepositoryError as exc:  # noqa: BLE001 - normalize any yfinance/network failure
            original_error = exc.__cause__ or exc
            if isinstance(original_error, ImportError):
                return ServiceResult.fail(
                    error=original_error,
                    message="yfinance is not installed. Install it with 'pip install yfinance'.",
                    metadata=request_metadata,
                    execution_time_ms=self._elapsed_ms(started_at),
                )
            return ServiceResult.fail(
                error=original_error,
                message=f"Failed to fetch history for ticker '{ticker_symbol}': {original_error}",
                metadata=request_metadata,
                execution_time_ms=self._elapsed_ms(started_at),
            )

        if history is None or history.empty:
            return ServiceResult.fail(
                error=ValueError(f"No data found for ticker '{ticker_symbol}'"),
                message=(
                    f"No historical data found for ticker '{ticker_symbol}'. "
                    "It may be delisted, invalid, or unsupported for the given period/interval."
                ),
                metadata=request_metadata,
                execution_time_ms=self._elapsed_ms(started_at),
            )

        history_records = history.reset_index().to_dict(orient="records")

        info: Optional[Dict[str, Any]]
        try:
            info = self._stock_repository.get_info(ticker_symbol) or None
        except RepositoryError as exc:  # noqa: BLE001 - company info is best-effort only
            original_error = exc.__cause__ or exc
            logger.warning(f"Could not fetch company info for '{ticker_symbol}': {original_error}")
            info = None

        harga = self._extract_latest_close(history_records)
        per = self._extract_info_metric(info, _PER_INFO_KEYS)
        roe = self._extract_info_metric(info, _ROE_INFO_KEYS)
        dividend_yield = self._extract_info_metric(info, _DIVIDEND_YIELD_INFO_KEYS)

        return ServiceResult.ok(
            data={
                MetadataKeys.TICKER: ticker_symbol,
                MetadataKeys.HISTORY: history_records,
                MetadataKeys.INFO: info,
                MetadataKeys.PRICE: harga,
                MetadataKeys.PER: per,
                MetadataKeys.ROE: roe,
                MetadataKeys.DIVIDEND_YIELD: dividend_yield,
            },
            message=f"Fetched {len(history_records)} row(s) of history for '{ticker_symbol}'.",
            metadata=request_metadata,
            execution_time_ms=self._elapsed_ms(started_at),
        )

    def health_check(self) -> bool:
        """Return whether a one-day history of the default ticker loads. Uses the network."""
        return self._stock_repository.health_check()