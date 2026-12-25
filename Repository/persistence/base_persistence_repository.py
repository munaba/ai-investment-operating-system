from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Optional, Sequence

from Core.exceptions import DatabaseError, RepositoryError
from Database.base_database import QueryResult
from Database.database_manager import DatabaseManager
from Database.session import Session
from Repository.base_repository import BaseRepository


class BasePersistenceRepository(BaseRepository):
    """Base for the tables of the AIOS database. Subclasses write their own SQL and run it with
    ``_execute`` or ``_session``. A failed statement raises ``RepositoryError``, with the
    ``DatabaseError`` as its ``__cause__``."""

    def __init__(self, database_manager: DatabaseManager) -> None:
        self._database_manager = database_manager

    def health_check(self) -> bool:
        return self._database_manager.health_check()

    def _execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> QueryResult:
        """Run one statement. Inside an open transaction it is part of that transaction."""
        try:
            return self._database_manager.execute(sql, params)
        except DatabaseError as exc:
            raise RepositoryError(
                f"Repository statement failed: {sql}", details={"error": str(exc)}
            ) from exc

    @contextmanager
    def _session(self, *, exclusive: bool = False) -> Iterator[Session]:
        """Open a transaction: commit at the end, roll back when the block raises. Inside another
        transaction it becomes a savepoint. ``exclusive`` takes the write lock at once and is an
        error inside another transaction."""
        try:
            with self._database_manager.session(exclusive=exclusive) as session:
                yield session
        except DatabaseError as exc:
            raise RepositoryError(
                "Repository session failed", details={"error": str(exc)}
            ) from exc