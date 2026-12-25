from __future__ import annotations

from typing import Any, Dict, Optional

from Core.exceptions import RepositoryError
from Core.request_defaults import DEFAULT_TICKER
from Repository.external.base_external_repository import BaseExternalRepository


class StockDataRepository(BaseExternalRepository):
    """Price history and company info from Yahoo (yfinance), returned as yfinance gives them."""

    def __init__(self, yfinance_module: Optional[Any] = None) -> None:
        """``yfinance_module`` is a stand-in for tests."""
        super().__init__(client=yfinance_module)

    def _resolve_client(self) -> Any:
        """Imports yfinance on first use. Raises ``RepositoryError`` when it is not installed."""
        if self._client is not None:
            return self._client
        try:
            import yfinance as yf  # noqa: PLC0415 - intentionally lazy, mirrors StockService
        except ImportError as exc:
            raise RepositoryError(
                "yfinance is not installed. Install it with 'pip install yfinance'.",
                details={"error": str(exc)},
            ) from exc
        return yf

    def get_history(
        self, ticker: str, period: str, interval: str, *, timeout: float = 30
    ) -> Any:
        """Price bars as a ``DataFrame``, empty when Yahoo has none. ``period`` and ``interval`` are
        yfinance values such as ``6mo`` and ``1d``; ``timeout`` is in seconds. Raises
        ``RepositoryError``."""

        client = self._resolve_client()

        def _fetch() -> Any:
            # Set the timeout here: _call() passes it only to a function that declares one, and
            # history() is declared as (*args, **kwargs).
            return client.Ticker(ticker).history(
                period=period, interval=interval, timeout=timeout
            )

        return self._call(_fetch)

    def get_info(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Raises ``RepositoryError`` when the request fails."""

        client = self._resolve_client()

        def _fetch() -> Any:
            return client.Ticker(ticker).info

        return self._call(_fetch)

    def health_check(self) -> bool:
        """Whether Yahoo returns a price for ``DEFAULT_TICKER``. Uses the network."""
        try:
            history = self.get_history(DEFAULT_TICKER, period="1d", interval="1d")
            return history is not None and not history.empty
        except RepositoryError:
            return False