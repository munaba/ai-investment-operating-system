from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


@dataclass
class QueryResult:
    """The outcome of one statement.

    Attributes:
        rows: One dict per row (column name to value). Empty when there are none.
        rowcount: Rows affected, or -1 when unknown.
        lastrowid: Id of the last inserted row, if any.
    """

    rows: List[Dict[str, Any]] = field(default_factory=list)
    rowcount: int = -1
    lastrowid: Optional[int] = None


class BaseDatabase(ABC):
    """The interface of a database backend.

    Transactions nest: ``begin`` inside a transaction opens a savepoint, so repository
    methods can call each other. The SQL text itself is not portable between backends
    (see ``Database/architecture.md``).
    """

    @abstractmethod
    def connect(self) -> None:
        """Open the connection. Does nothing when it is already open."""
        raise NotImplementedError

    @abstractmethod
    def disconnect(self) -> None:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> QueryResult:
        """Run one statement. Raises ``DatabaseError`` when it fails."""
        raise NotImplementedError

    @abstractmethod
    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> QueryResult:
        """Run one statement for many parameter sets. ``rows`` is always empty."""
        raise NotImplementedError

    @abstractmethod
    def begin(self, *, exclusive: bool = False) -> None:
        """Start a transaction, or a savepoint when one is already active.

        Args:
            exclusive: Block every other writer, also in other processes. Only allowed for
                the outermost transaction.

        Raises:
            DatabaseError: If it cannot start, or if a nested call asks for ``exclusive``.
        """
        raise NotImplementedError

    @abstractmethod
    def commit(self) -> None:
        """End the innermost transaction or savepoint. Only the outermost commit saves the data.

        Raises:
            DatabaseError: If no transaction is active or the commit fails.
        """
        raise NotImplementedError

    @abstractmethod
    def rollback(self) -> None:
        """Undo the innermost transaction or savepoint. Does nothing when none is active."""
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> bool:
        """Return whether the database answers. Must not raise."""
        raise NotImplementedError