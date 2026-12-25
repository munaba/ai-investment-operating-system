from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict

from Core.config import config

_DEFAULT_DB_PATH: str = "data/investment_platform.db"
_DEFAULT_TIMEOUT: float = 30.0
_DEFAULT_JOURNAL_MODE: str = "WAL"
_DEFAULT_SYNCHRONOUS: str = "NORMAL"
_DEFAULT_FOREIGN_KEYS: bool = True
_DEFAULT_URI_MODE: bool = False


@dataclass
class DatabaseConfig:
    """SQLite connection settings.

    Attributes:
        timeout: Seconds to wait for a locked database.
        journal_mode: SQLite journal mode, for example ``"WAL"``.
        synchronous: SQLite ``synchronous`` pragma, for example ``"NORMAL"``.
        foreign_keys: Whether SQLite enforces foreign keys.
        extra_pragmas: More pragmas, by name. ``SQLiteDatabase`` allows a fixed list.
        uri_mode: Read ``db_path`` as an SQLite URI. Needed to share an in-memory
            database between threads: ``"file::memory:?cache=shared"``.
    """

    db_path: Path = field(default_factory=lambda: Path(_DEFAULT_DB_PATH))
    timeout: float = _DEFAULT_TIMEOUT
    journal_mode: str = _DEFAULT_JOURNAL_MODE
    synchronous: str = _DEFAULT_SYNCHRONOUS
    foreign_keys: bool = _DEFAULT_FOREIGN_KEYS
    extra_pragmas: Dict[str, Any] = field(default_factory=dict)
    uri_mode: bool = _DEFAULT_URI_MODE

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        """Read the ``DB_*`` settings; a missing one uses the default."""
        return cls(
            db_path=Path(config.get_str("DB_PATH", _DEFAULT_DB_PATH)),
            timeout=config.get_float("DB_TIMEOUT", _DEFAULT_TIMEOUT),
            journal_mode=config.get_str("DB_JOURNAL_MODE", _DEFAULT_JOURNAL_MODE),
            synchronous=config.get_str("DB_SYNCHRONOUS", _DEFAULT_SYNCHRONOUS),
            foreign_keys=config.get_bool("DB_FOREIGN_KEYS", _DEFAULT_FOREIGN_KEYS),
            uri_mode=config.get_bool("DB_URI_MODE", _DEFAULT_URI_MODE),
        )