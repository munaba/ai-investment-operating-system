"""MarketRegimeService: the market regime of one symbol, now or on a past date.

It fetches daily prices from Yahoo and lets ``MarketRegimeEngine`` classify them. Nothing is
stored. Prices are fetched for the last ``REGIME_LOOKBACK_PERIOD`` only, counted from today, so a
date older than that gives ``insufficient_data``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from Business.market_regime_engine import (
    MarketRegimeClassification,
    MarketRegimeEngine,
    STATUS_INSUFFICIENT_DATA,
)
from Core.exceptions import RepositoryError
from Core.logger import get_logger
from Repository.external.stock_data_repository import StockDataRepository

logger = get_logger(__name__)

#: Counted back from today, also when ``as_of`` is given.
REGIME_LOOKBACK_PERIOD: str = "6mo"
REGIME_LOOKBACK_INTERVAL: str = "1d"

#: Trading days to classify: the last ones up to ``as_of``.
REGIME_WINDOW_BARS: int = 20


class MarketRegimeService:
    """Fetches prices and classifies them. A failed fetch gives ``insufficient_data``."""

    def __init__(
        self,
        stock_data_repository: StockDataRepository,
        market_regime_engine: MarketRegimeEngine,
    ) -> None:
        self._stock_data_repository = stock_data_repository
        self._market_regime_engine = market_regime_engine

    def classify_symbol_regime(
        self, symbol: str, as_of: Optional[str] = None
    ) -> MarketRegimeClassification:
        """Classify ``symbol`` from its last ``REGIME_WINDOW_BARS`` closes.

        Args:
            symbol: Yahoo ticker, used as given.
            as_of: ISO-8601 timestamp. Bars after its date are ignored; the bar of the date
                itself is used, including its close. ``None`` or an unreadable value means now.
        """
        try:
            history = self._stock_data_repository.get_history(
                symbol, period=REGIME_LOOKBACK_PERIOD, interval=REGIME_LOOKBACK_INTERVAL
            )
        except RepositoryError as exc:
            logger.warning(
                f"MarketRegimeService: could not fetch history for '{symbol}': {exc}"
            )
            return self._insufficient(bar_count=0)

        if history is None or history.empty:
            return self._insufficient(bar_count=0)

        records = history.reset_index().to_dict(orient="records")
        closes = self._extract_closes(records, as_of)

        window = closes[-REGIME_WINDOW_BARS:] if closes else []
        return self._market_regime_engine.classify(window)

    @staticmethod
    def _extract_closes(records: List[Any], as_of: Optional[str]) -> List[float]:
        """The usable closes up to the date of ``as_of``, oldest first. Records without a numeric
        close are skipped: Yahoo can return NaN.
        """
        as_of_date = None
        if as_of:
            try:
                as_of_date = datetime.fromisoformat(as_of.replace("Z", "+00:00")).date()
            except ValueError:
                as_of_date = None

        closes: List[float] = []
        for record in records:
            close = record.get("Close")
            if close is None:
                continue
            try:
                close_value = float(close)
            except (TypeError, ValueError):
                continue
            if close_value != close_value:  # NaN is not equal to itself
                continue

            if as_of_date is not None:
                bar_date = record.get("Date")
                bar_day = MarketRegimeService._coerce_date(bar_date)
                if bar_day is not None and bar_day > as_of_date:
                    continue

            closes.append(close_value)

        return closes

    @staticmethod
    def _coerce_date(bar_date: Any):
        """The date of a pandas or datetime value or an ISO string, ``None`` if it is something
        else.
        """
        if bar_date is None:
            return None
        if hasattr(bar_date, "date"):
            try:
                return bar_date.date()
            except Exception:  # noqa: BLE001 - defensive, never raises
                return None
        if isinstance(bar_date, str):
            try:
                return datetime.fromisoformat(bar_date.replace("Z", "+00:00")).date()
            except ValueError:
                return None
        return None

    @staticmethod
    def _insufficient(bar_count: int) -> MarketRegimeClassification:
        return MarketRegimeClassification(
            status=STATUS_INSUFFICIENT_DATA,
            regime=None,
            volatility=None,
            efficiency_ratio=None,
            bar_count=bar_count,
        )