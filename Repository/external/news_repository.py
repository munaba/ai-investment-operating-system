from __future__ import annotations

import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, List, Optional

from Core.exceptions import RepositoryError
from Repository.external.base_external_repository import BaseExternalRepository


class NewsRepository(BaseExternalRepository):
    """News for a ticker: Yahoo first, Google News when Yahoo has none. ``NewsService`` checks and
    normalizes the result."""

    def __init__(self, yfinance_module: Optional[Any] = None) -> None:
        """``yfinance_module`` is a stand-in for tests. With one, Google News is never asked."""
        super().__init__(client=yfinance_module)

    def _resolve_client(self) -> Any:
        """Imports yfinance on first use. Raises ``RepositoryError`` when it is not installed."""
        if self._client is not None:
            return self._client
        try:
            import yfinance as yf  # noqa: PLC0415 - intentionally lazy, mirrors StockDataRepository
        except ImportError as exc:
            raise RepositoryError(
                "yfinance is not installed. Install it with 'pip install yfinance'.",
                details={"error": str(exc)},
            ) from exc
        return yf

    def get_news(self, ticker: str) -> Any:
        """The news as the source returns it, so do not trust the type. Raises ``RepositoryError``
        when the request fails."""
        client = self._resolve_client()

        def _fetch() -> Any:
            ticker_obj = client.Ticker(ticker)
            raw_news = getattr(ticker_obj, "news", None)
            if raw_news or self._client is not None:
                return raw_news

            # Yahoo can return an empty list for an IDX stock that does have news.
            return self._fetch_google_news_rss(ticker)

        return self._call(_fetch)

    @staticmethod
    def _fetch_google_news_rss(ticker: str) -> List[dict]:
        base_symbol = ticker.split(".", 1)[0]

        # English first: the sentiment word list in MarketNewsTool is English, so every Indonesian
        # headline would count as neutral. Indonesian news is the fallback.
        queries = (
            (f"{base_symbol} stock Indonesia", "en-US", "US", "US:en"),
            (f"{base_symbol} saham", "id", "ID", "ID:id"),
        )

        for query_text, lang, geo, edition in queries:
            query = urllib.parse.quote_plus(query_text)
            url = (
                f"https://news.google.com/rss/search?q={query}"
                f"&hl={lang}&gl={geo}&ceid={edition}"
            )
            request = urllib.request.Request(
                url, headers={"User-Agent": "AIOS/1.0"}
            )
            with urllib.request.urlopen(request, timeout=8) as response:
                root = ET.fromstring(response.read())

            items: List[dict] = []
            for item in root.findall("./channel/item")[:10]:
                title = item.findtext("title") or ""
                link = item.findtext("link") or ""
                pub_date = item.findtext("pubDate")
                source = item.findtext("source") or "Google News"
                if title:
                    items.append({
                        "title": title,
                        "link": link,
                        "publisher": source,
                        "pubDate": pub_date,
                        "summary": None,
                        "relatedTickers": [ticker],
                    })
            if items:
                return items

        return []

    def health_check(self) -> bool:
        """Whether yfinance is installed. Makes no request."""
        try:
            self._resolve_client()
            return True
        except RepositoryError:
            return False