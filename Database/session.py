from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator, Optional, Sequence

from .base_database import BaseDatabase, QueryResult


class Session:
    """Runs statements inside the transaction opened by ``transaction``."""

    def __init__(self, database: BaseDatabase) -> None:
        self._database = database

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> QueryResult:
        return self._database.execute(sql, params)

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> QueryResult:
        return self._database.executemany(sql, seq_of_params)


@contextmanager
def transaction(database: BaseDatabase, *, exclusive: bool = False) -> Iterator[Session]:
    """Run a block in one transaction: commit at the end, roll back when it raises.

    Inside another transaction this opens a savepoint. ``exclusive`` is passed to
    ``BaseDatabase.begin``.
    """
    database.begin(exclusive=exclusive)
    session = Session(database)
    try:
        yield session
    except Exception:
        database.rollback()
        raise
    else:
        database.commit()