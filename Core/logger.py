from __future__ import annotations
 
import copy
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from typing import ClassVar, Dict, Optional

from Core.redaction import redact_secrets
 
_LOG_DIR: Path = Path("logs")
_LOG_FILE: Path = _LOG_DIR / "app.log"
_LOG_FORMAT: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(module)s:%(lineno)d | %(message)s"
_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"
 
_MAX_BYTES: int = 5 * 1024 * 1024
_BACKUP_COUNT: int = 5
 
 
class WinError32SafeRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler that survives Windows refusing the rename (WinError 32)."""

    _rollover_warned = False

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except PermissionError as exc:
            if getattr(exc, "winerror", None) != 32:
                raise
            # The base class closes the stream before renaming; reopen the
            # unchanged original file so records are still written.
            if self.stream is None and not self._closed:
                self.stream = self._open()
            if not self._rollover_warned:
                self._rollover_warned = True
                logging.getLogger(__name__).warning(
                    "Log rollover skipped (WinError 32), still writing to %s",
                    self.baseFilename,
                )


class RedactingFormatter(logging.Formatter):
    """Removes credentials from the finished log line, so the message, its arguments and a traceback
    are all covered. Errors from ``requests`` quote full URLs, which hold the Telegram or Discord
    token."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record))


class ConsoleFormatter(RedactingFormatter):
    """No traceback for errors main.py itself reports: it prints a clear message
    and the traceback is in the log file. Other modules keep theirs, because the
    tick wrapper raises an alert when it sees one."""

    def format(self, record: logging.LogRecord) -> str:
        if record.name == "__main__" and record.exc_info:
            record = copy.copy(record)
            record.exc_info = record.exc_text = None
        return super().format(record)


class LoggerFactory:
    """Creates and caches the loggers. One shared instance."""
 
    _instance: Optional["LoggerFactory"] = None
    _lock: Lock = Lock()
    _loggers: ClassVar[Dict[str, logging.Logger]] = {}  # shared by design (singleton cache)
    _handlers: ClassVar[tuple[logging.Handler, ...]] = ()
 
    def __new__(cls) -> "LoggerFactory":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._ensure_log_dir()
        return cls._instance
 
    @staticmethod
    def _ensure_log_dir() -> None:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
 
    def _shared_handlers(self) -> tuple[logging.Handler, ...]:
        """One console and one file handler for all loggers.

        Windows cannot rename a file that is open elsewhere, so with a file handler per logger the
        log would never rotate.
        """
        if not self._handlers:
            formatter = RedactingFormatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT)
            console = logging.StreamHandler(stream=sys.stdout)
            # The file keeps every DEBUG line. The console leaves them out: they were 72% of the
            # tick log. AIOS_LOG_LEVEL=DEBUG brings them back.
            console.setLevel(logging.getLevelNamesMapping().get(
                os.environ.get("AIOS_LOG_LEVEL", "").strip().upper(), logging.INFO))
            file = WinError32SafeRotatingFileHandler(
                filename=_LOG_FILE, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8",
            )
            console.setFormatter(ConsoleFormatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT))
            file.setFormatter(formatter)
            type(self)._handlers = (console, file)
        return self._handlers

    def get_logger(self, name: str = "agent_framework", level: int = logging.DEBUG) -> logging.Logger:
        """Loggers are cached by name, so ``level`` only counts the first time."""
        if name in self._loggers:
            return self._loggers[name]
 
        with self._lock:
            if name in self._loggers:
                return self._loggers[name]
 
            logger = logging.getLogger(name)
            logger.setLevel(level)
        
            logger.propagate = False
 
            if not logger.handlers:
                for handler in self._shared_handlers():
                    logger.addHandler(handler)
 
            self._loggers[name] = logger
            return logger
 
 
def get_logger(name: str = "agent_framework", level: int = logging.DEBUG) -> logging.Logger:
    """The logger for ``name``. Writes to the console and ``logs/app.log`` (in the working
    folder)."""
    return LoggerFactory().get_logger(name=name, level=level)