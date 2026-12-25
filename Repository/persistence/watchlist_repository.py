from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class WatchlistRepository(BasePersistenceRepository):
    """The user's watchlist: each ticker and the time it was added."""

    def add(self, ticker: str) -> None:
        """A ticker that is already there stays as it is, with its old ``added_at``."""
        added_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            "INSERT OR IGNORE INTO watchlist (ticker, added_at) VALUES (?, ?)",
            (ticker, added_at),
        )

    def remove(self, ticker: str) -> None:
        """Does nothing when the ticker is not on the list."""
        self._execute("DELETE FROM watchlist WHERE ticker = ?", (ticker,))

    def exists(self, ticker: str) -> bool:
        result = self._execute("SELECT 1 FROM watchlist WHERE ticker = ?", (ticker,))
        return len(result.rows) > 0

    def list_all(self) -> List[str]:
        """Oldest first."""
        result = self._execute("SELECT ticker FROM watchlist ORDER BY added_at ASC")
        return [row["ticker"] for row in result.rows]