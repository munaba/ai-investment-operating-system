from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Optional, Sequence

from Core.logger import get_logger
from .base_database import BaseDatabase, QueryResult
from .database_config import DatabaseConfig
from .session import Session, transaction

logger = get_logger(__name__)


class DatabaseManager:
    """Gives the repositories one database: statements, sessions and shutdown.

    ``config`` is kept for diagnostics only; changing it does not change ``database``.
    """

    def __init__(self, database: BaseDatabase, config: Optional[DatabaseConfig] = None) -> None:
        self._database: BaseDatabase = database
        self.config: Optional[DatabaseConfig] = config

    @property
    def database(self) -> BaseDatabase:
        return self._database

    @property
    def is_connected(self) -> bool:
        return self._database.is_connected

    def connect(self) -> None:
        self._database.connect()

    def disconnect(self) -> None:
        """Close the connection of the calling thread."""
        self._database.disconnect()

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> QueryResult:
        """Run one statement outside an explicit transaction."""
        return self._database.execute(sql, params)

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> QueryResult:
        return self._database.executemany(sql, seq_of_params)

    @contextmanager
    def session(self, *, exclusive: bool = False) -> Iterator[Session]:
        """Open a transaction: commit at the end of the block, roll back when it raises.

        Inside another transaction this is a savepoint. ``exclusive`` blocks all other
        writers, also in other processes, and is only allowed for the outermost one.
        """
        with transaction(self._database, exclusive=exclusive) as active_session:
            yield active_session

    def health_check(self) -> bool:
        """Return whether the database answers. Never raises."""
        try:
            return self._database.health_check()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"DatabaseManager.health_check failed: {exc}")
            return False

    def close_all(self) -> None:
        """Close the connections of all threads."""
        db = self._database
        if hasattr(db, "close_all"):
            db.close_all()
        else:
            self.disconnect()