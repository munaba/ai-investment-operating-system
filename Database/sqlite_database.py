"""SQLite backend: one connection per thread, with nested transactions.

A plain ``:memory:`` path is refused, because every thread would get its own empty
database. ``DatabaseConfig(db_path="file::memory:?cache=shared", uri_mode=True)``
shares one, but SQLite deletes it when the last connection closes.
"""

from __future__ import annotations

import sqlite3
import threading
import weakref
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from Core.exceptions import DatabaseError
from Core.logger import get_logger
from .base_database import BaseDatabase, QueryResult
from .database_config import DatabaseConfig

logger = get_logger(__name__)

_BARE_MEMORY_PATH = ":memory:"


_instances: "weakref.WeakSet[SQLiteDatabase]" = weakref.WeakSet()


def _register_instance(instance: "SQLiteDatabase") -> None:
    _instances.add(instance)


def close_all_instances() -> None:
    """Close the connections of every ``SQLiteDatabase`` in this process."""
    for instance in list(_instances):
        try:
            instance.close_all()
        except Exception:
            pass
    _instances.clear()
_ROOT_TRANSACTION = "__root__"


class SQLiteDatabase(BaseDatabase):
    """Runs statements for any number of threads.

    Each thread opens its own connection on first use. After ``close_all`` the object
    cannot be used again.
    """

    def __init__(self, config: Optional[DatabaseConfig] = None) -> None:
        """Store the settings; the connection opens on first use.

        Raises:
            DatabaseError: If the path is a plain ``:memory:`` without ``uri_mode``.
        """
        self.config: DatabaseConfig = config or DatabaseConfig.from_env()
        self._local: threading.local = threading.local()
        self._registry_lock: threading.Lock = threading.Lock()
        # Thread id to connection, so close_all() can reach the connections of all threads.
        self._connections: Dict[int, sqlite3.Connection] = {}
        self._finalizers: Dict[int, "weakref.finalize"] = {}
        self._closed: bool = False
        self._reject_unsafe_bare_memory_path()
        _register_instance(self)

    def _reject_unsafe_bare_memory_path(self) -> None:
        if str(self.config.db_path) == _BARE_MEMORY_PATH and not self.config.uri_mode:
            raise DatabaseError(
                "Refusing to use a bare ':memory:' database path: "
                "SQLiteDatabase gives each thread its own connection, so "
                "every thread would silently get its own separate, empty "
                "in-memory database. Use a shared-cache URI instead, e.g. "
                "DatabaseConfig(db_path='file::memory:?cache=shared', "
                "uri_mode=True), or use a real file path.",
                details={"db_path": _BARE_MEMORY_PATH},
            )

    @property
    def is_connected(self) -> bool:
        """Whether the calling thread has a connection."""
        return getattr(self._local, "connection", None) is not None

    @property
    def in_transaction(self) -> bool:
        """Whether the calling thread has an open transaction or savepoint."""
        return bool(getattr(self._local, "savepoint_stack", None))

    @property
    def active_connection_count(self) -> int:
        """Number of open connections over all threads."""
        with self._registry_lock:
            return len(self._connections)

    def connect(self) -> None:
        """Open a connection for the calling thread, unless it already has one.

        Creates the folder of the database file when it is missing.

        Raises:
            DatabaseError: If it cannot connect, or after ``close_all``.
            ValueError: If a pragma setting is not allowed.
        """
        if self._closed:
            raise DatabaseError("database was closed via close_all()")
        if self.is_connected:
            return
        path_str = str(self.config.db_path)
        try:
            if not self.config.uri_mode:
                Path(path_str).parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(
                path_str,
                timeout=self.config.timeout,
                isolation_level=None,  # transactions are started and ended by begin/commit/rollback
                # A thread only uses its own connection. The exception is closing: at shutdown,
                # or after a thread is gone, another thread does it. With the default True that
                # close fails and the file handle leaks.
                check_same_thread=False,
                uri=self.config.uri_mode,
            )
            connection.row_factory = sqlite3.Row
            self._apply_pragmas(connection)
            self._local.connection = connection
            self._local.savepoint_stack = []
            ident = threading.get_ident()
            # Safety net: close the connection when its thread is garbage collected without
            # calling disconnect(). The finalizer is stored, so disconnect() and close_all()
            # can detach it and it does not run for a connection they already closed.
            finalizer = weakref.finalize(
                threading.current_thread(),
                self._reclaim_leaked_connection,
                connection,
                ident,
            )
            self._local.finalizer = finalizer
            with self._registry_lock:
                self._connections[ident] = connection
                self._finalizers[ident] = finalizer
            logger.debug(f"SQLiteDatabase connected at '{path_str}' (thread={ident})")
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Failed to connect to SQLite database at '{path_str}'",
                details={"error": str(exc)},
            ) from exc

    def _reclaim_leaked_connection(self, connection: sqlite3.Connection, ident: int) -> None:
        """Close the connection of a thread that ended without ``disconnect``. Never raises.

        The close must not wait for the garbage collector: Windows does not let anyone
        delete or replace a file that is still open.
        """
        with self._registry_lock:
            self._connections.pop(ident, None)
            self._finalizers.pop(ident, None)
        try:
            connection.close()
        except sqlite3.Error as exc:  # noqa: BLE001
            logger.warning(f"Error closing leaked connection for thread {ident}: {exc}")
        logger.debug(f"Reclaimed and closed leaked connection for thread {ident}")

    def _apply_pragmas(self, connection: sqlite3.Connection) -> None:
        """Apply the configured pragmas to a new connection.

        Names in ``extra_pragmas`` must be in a fixed list, because they become part of the
        SQL text. Their values are not checked, so they must come from trusted settings.
        """
        ALLOWED_PRAGMAS = frozenset({
            "journal_mode",
            "synchronous",
            "foreign_keys",
            "busy_timeout",
            "cache_size",
            "temp_store",
            "mmap_size",
            "page_size",
            "auto_vacuum",
        })
        cursor = connection.cursor()
        try:
            if self.config.journal_mode not in {"WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF"}:
                raise ValueError(f"Invalid journal_mode: {self.config.journal_mode}")
            cursor.execute(f"PRAGMA journal_mode = {self.config.journal_mode}")
            
            if self.config.synchronous not in {"OFF", "NORMAL", "FULL", "EXTRA", "0", "1", "2", "3"}:
                raise ValueError(f"Invalid synchronous: {self.config.synchronous}")
            cursor.execute(f"PRAGMA synchronous = {self.config.synchronous}")
            
            cursor.execute(f"PRAGMA foreign_keys = {'ON' if self.config.foreign_keys else 'OFF'}")
            
            for pragma_name, pragma_value in self.config.extra_pragmas.items():
                if pragma_name not in ALLOWED_PRAGMAS:
                    raise ValueError(f"PRAGMA '{pragma_name}' is not allowed")
                cursor.execute(f"PRAGMA {pragma_name} = {pragma_value}")
        finally:
            cursor.close()

    def disconnect(self) -> None:
        """Close the connection of the calling thread, if any. Never raises."""
        connection = getattr(self._local, "connection", None)
        if connection is None:
            return
        ident = threading.get_ident()
        finalizer = getattr(self._local, "finalizer", None)
        if finalizer is not None:
            finalizer.detach()  # closed here, so the safety net is not needed
        try:
            connection.close()
        except sqlite3.Error as exc:  # noqa: BLE001
            logger.warning(f"Error while closing SQLite connection: {exc}")
        finally:
            self._local.connection = None
            self._local.savepoint_stack = []
            self._local.finalizer = None
            with self._registry_lock:
                self._connections.pop(ident, None)
                self._finalizers.pop(ident, None)
            logger.debug(f"SQLiteDatabase disconnected (thread={ident})")

    def close_all(self) -> None:
        """Close the connections of all threads, for shutdown. Never raises.

        Any later use of this object raises ``DatabaseError``. A connection that cannot be
        closed keeps its finalizer, so it can still be closed later.
        """
        self._closed = True
        with self._registry_lock:
            connections = list(self._connections.items())

        calling_ident = threading.get_ident()
        closed_count = 0
        for ident, connection in connections:
            try:
                connection.close()
            except sqlite3.Error as exc:  # noqa: BLE001
                logger.warning(
                    f"Error closing connection for thread {ident} during "
                    f"close_all(): {exc}. Leaving its leak-detection "
                    f"finalizer attached as a safety net."
                )
                continue  # keep its finalizer

            closed_count += 1
            with self._registry_lock:
                self._connections.pop(ident, None)
                finalizer = self._finalizers.pop(ident, None)
            if finalizer is not None:
                finalizer.detach()

            if ident == calling_ident:
                # The state of this thread must not point to a closed connection.
                self._local.connection = None
                self._local.savepoint_stack = []
                self._local.finalizer = None
        logger.debug(
            f"SQLiteDatabase.close_all() closed {closed_count}/{len(connections)} "
            f"tracked connection(s)"
        )

    def _ensure_connected(self) -> sqlite3.Connection:
        if not self.is_connected:
            self.connect()
        return self._local.connection

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return dict(row)

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> QueryResult:
        """Run one statement on the connection of the calling thread."""
        connection = self._ensure_connected()
        try:
            cursor = connection.cursor()
            cursor.execute(sql, params or [])
            rows: List[Dict[str, Any]] = (
                [self._row_to_dict(row) for row in cursor.fetchall()]
                if cursor.description is not None
                else []
            )
            result = QueryResult(rows=rows, rowcount=cursor.rowcount, lastrowid=cursor.lastrowid)
            cursor.close()
            return result
        except sqlite3.Error as exc:
            raise DatabaseError(f"SQLite execute failed: {sql}", details={"error": str(exc)}) from exc

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> QueryResult:
        """Run one statement for many parameter sets. ``rows`` is always empty."""
        connection = self._ensure_connected()
        try:
            cursor = connection.cursor()
            cursor.executemany(sql, seq_of_params)
            result = QueryResult(rows=[], rowcount=cursor.rowcount, lastrowid=cursor.lastrowid)
            cursor.close()
            return result
        except sqlite3.Error as exc:
            raise DatabaseError(f"SQLite executemany failed: {sql}", details={"error": str(exc)}) from exc

    def begin(self, *, exclusive: bool = False) -> None:
        """Start a transaction, or a savepoint when one is already active.

        ``exclusive`` uses ``BEGIN EXCLUSIVE``, which locks the file at once instead of at
        the first write. It is only allowed for the outermost transaction.
        """
        connection = self._ensure_connected()
        stack: List[str] = self._local.savepoint_stack
        try:
            if not stack:
                connection.execute("BEGIN EXCLUSIVE" if exclusive else "BEGIN")
                stack.append(_ROOT_TRANSACTION)
            else:
                if exclusive:
                    raise DatabaseError(
                        "exclusive=True is only valid for a new top-level "
                        "transaction, not a nested savepoint (a transaction "
                        "is already active on this connection)."
                    )
                savepoint_name = f"sp_{len(stack)}"
                # The name becomes part of the SQL text.
                import re

                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", savepoint_name):
                    raise DatabaseError(
                        f"Invalid SAVEPOINT name: {savepoint_name}",
                        details={"error": "Name must match ^[A-Za-z_][A-Za-z0-9_]*$"},
                    )
                connection.execute(f"SAVEPOINT {savepoint_name}")
                stack.append(savepoint_name)
        except sqlite3.Error as exc:
            raise DatabaseError("Failed to begin transaction", details={"error": str(exc)}) from exc

    def commit(self) -> None:
        """End the innermost transaction or savepoint.

        Raises:
            DatabaseError: If no transaction is active or the commit fails.
        """
        connection = self._ensure_connected()
        stack: List[str] = self._local.savepoint_stack
        if not stack:
            raise DatabaseError("No active transaction to commit")
        try:
            name = stack.pop()
            if name == _ROOT_TRANSACTION:
                connection.commit()
            else:
                connection.execute(f"RELEASE SAVEPOINT {name}")
        except sqlite3.Error as exc:
            raise DatabaseError("Failed to commit transaction", details={"error": str(exc)}) from exc

    def rollback(self) -> None:
        """Undo the innermost transaction or savepoint, if any. Errors are only logged."""
        connection = getattr(self._local, "connection", None)
        stack: Optional[List[str]] = getattr(self._local, "savepoint_stack", None)
        if connection is None or not stack:
            return
        try:
            name = stack.pop()
            if name == _ROOT_TRANSACTION:
                connection.rollback()
            else:
                connection.execute(f"ROLLBACK TO SAVEPOINT {name}")
                connection.execute(f"RELEASE SAVEPOINT {name}")
        except sqlite3.Error as exc:  # noqa: BLE001
            logger.warning(f"Error while rolling back transaction: {exc}")

    def health_check(self) -> bool:
        """Return whether ``SELECT 1`` works. Never raises."""
        try:
            result = self.execute("SELECT 1")
            return len(result.rows) == 1
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"SQLiteDatabase health_check failed: {exc}")
            return False