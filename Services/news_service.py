from __future__ import annotations
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from Core.exceptions import AgentError, RepositoryError
from Core.logger import get_logger
from Core.request_defaults import DEFAULT_MAX_NEWS, DEFAULT_TICKER
from Repository.external.news_repository import NewsRepository
from Services.base_service import BaseService
from Services.service_context import ServiceContext
from Services.service_result import ServiceResult
from Services.metadata_keys import MetadataKeys

logger = get_logger(__name__)


class NewsServiceError(AgentError):
    """News could not be fetched. ``NewsService.execute`` turns it into a failed result."""


class NewsService(BaseService):
    """Fetches recent news of one ticker from Yahoo Finance.

    ``yfinance_module`` replaces the real module in tests. It is ignored when a
    ``news_repository`` is given.
    """

    def __init__(
        self,
        yfinance_module: Optional[Any] = None,
        news_repository: Optional[NewsRepository] = None,
    ) -> None:
        if news_repository is not None:
            self._repository = news_repository
        else:
            self._repository = NewsRepository(yfinance_module=yfinance_module)

    @property
    def name(self) -> str:
        return "news_service"

    @property
    def description(self) -> str:
        return "Fetches recent news articles for a stock ticker using yfinance."

    @property
    def category(self) -> str:
        return "finance"

    def execute(self, context: ServiceContext) -> ServiceResult:
        """Fetch the news of the ``ticker`` in the metadata, at most ``max_news`` items.

        The result data holds ``ticker``, ``news`` and ``total_news``. Never raises: every
        error becomes a failed result.
        """
        started_at = time.monotonic()
        try:
            ticker = self._resolve_ticker(context)
            max_news = self._resolve_max_news(context)

            raw_news = self._fetch_raw_news(ticker)

            news_items = [self._normalize_news_item(item) for item in raw_news[:max_news]]

            elapsed_ms = (time.monotonic() - started_at) * 1000
            return ServiceResult.ok(
                data={
                    MetadataKeys.TICKER: ticker,
                    MetadataKeys.NEWS: news_items,
                    MetadataKeys.TOTAL_NEWS: len(news_items),
                },
                message=f"Fetched {len(news_items)} news item(s) for '{ticker}'.",
                execution_time_ms=elapsed_ms,
            )
        except NewsServiceError as exc:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.warning(f"NewsService.execute failed: {exc}")
            return ServiceResult.fail(exc, execution_time_ms=elapsed_ms)
        except Exception as exc:  # noqa: BLE001 - normalize any unexpected failure
            elapsed_ms = (time.monotonic() - started_at) * 1000
            wrapped = NewsServiceError(
                "Unexpected error while fetching news", details={"error": str(exc)}
            )
            logger.error(f"NewsService.execute unexpected error: {exc}")
            return ServiceResult.fail(wrapped, execution_time_ms=elapsed_ms)

    @staticmethod
    def _resolve_ticker(context: ServiceContext) -> str:
        ticker = context.get_metadata(MetadataKeys.TICKER, DEFAULT_TICKER)
        if not isinstance(ticker, str) or not ticker.strip():
            raise NewsServiceError(
                "ticker must be a non-empty string", details={"ticker": ticker}
            )
        return ticker.strip()

    @staticmethod
    def _resolve_max_news(context: ServiceContext) -> int:
        raw_value = context.get_metadata(MetadataKeys.MAX_NEWS, DEFAULT_MAX_NEWS)
        try:
            max_news = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise NewsServiceError(
                f"max_news must be an integer, got {raw_value!r}",
                details={"max_news": raw_value},
            ) from exc
        if max_news <= 0:
            raise NewsServiceError(
                f"max_news must be a positive integer, got {max_news}",
                details={"max_news": max_news},
            )
        return max_news

    def _fetch_raw_news(self, ticker: str) -> List[Dict[str, Any]]:
        """Return the raw Yahoo items. An empty or unexpected answer gives an empty list."""
        try:
            raw_news = self._repository.get_news(ticker)
        except RepositoryError as exc:
            raise NewsServiceError(
                f"Failed to fetch news for ticker '{ticker}'",
                details={"ticker": ticker, "error": exc.details.get("error", str(exc))},
            ) from exc

        raw_news = raw_news or []
        if not isinstance(raw_news, list):
            return []
        return raw_news

    def _normalize_news_item(self, raw_item: Any) -> Dict[str, Any]:
        """Turn one Yahoo item into a dict with fixed keys.

        Yahoo has two formats: an old flat one, and a newer one nested under ``content``.
        """
        if not isinstance(raw_item, dict):
            raw_item = {}
        content = raw_item.get("content")
        content = content if isinstance(content, dict) else {}

        title = raw_item.get("title") or content.get("title") or ""
        publisher = self._extract_publisher(raw_item, content)
        link = self._extract_link(raw_item, content)
        published_time = self._normalize_published_time(
            raw_item.get("providerPublishTime", content.get("pubDate"))
        )
        summary = raw_item.get("summary") or content.get("summary") or None

        related_tickers = raw_item.get("relatedTickers")
        if not isinstance(related_tickers, list):
            related_tickers = []

        return {
            "title": title,
            "publisher": publisher,
            "link": link,
            "published_time": published_time,
            "summary": summary,
            "related_tickers": related_tickers,
        }

    @staticmethod
    def _extract_publisher(raw_item: Dict[str, Any], content: Dict[str, Any]) -> str:
        publisher = raw_item.get("publisher")
        if publisher:
            return str(publisher)
        provider = content.get("provider")
        if isinstance(provider, dict) and provider.get("displayName"):
            return str(provider["displayName"])
        return ""

    @staticmethod
    def _extract_link(raw_item: Dict[str, Any], content: Dict[str, Any]) -> str:
        link = raw_item.get("link")
        if link:
            return str(link)
        for url_field in ("canonicalUrl", "clickThroughUrl"):
            url_obj = content.get(url_field)
            if isinstance(url_obj, dict) and url_obj.get("url"):
                return str(url_obj["url"])
        return ""

    @staticmethod
    def _normalize_published_time(value: Any) -> Optional[str]:
        """Return the time as text, or None when it cannot be read.

        The old format has a Unix time in seconds, which becomes ISO-8601 UTC. The newer
        format has an ISO string, which is returned unchanged.
        """
        if value is None:
            return None
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
            except (OverflowError, OSError, ValueError):
                return None
        if isinstance(value, str):
            return value
        return None

    def health_check(self) -> bool:
        """Return whether ``yfinance`` is available. Makes no network call and never raises."""
        try:
            return self._repository.health_check()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"NewsService.health_check failed: {exc}")
            return False