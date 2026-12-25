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
    """Formatter that strips credentials from the final log line.

    Applied to every handler, so a message, its %-args and any traceback
    (``exc_info=True``) are all redacted, whichever module logged them:
    ``requests`` errors quote full URLs (Telegram bot token, Discord
    webhook token) and provider SDKs may echo keys.
    """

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
    """Thread-safe singleton factory that creates and caches configured loggers.
 
    Ensures the ``logs`` directory exists, and that each named logger is
    configured with a console handler and a rotating file handler exactly
    once, avoiding duplicate log lines on repeated ``get_logger`` calls.
    """
 
    _instance: Optional["LoggerFactory"] = None
    _lock: Lock = Lock()
    _loggers: ClassVar[Dict[str, logging.Logger]] = {}  # shared by design (singleton cache)
    _handlers: ClassVar[tuple[logging.Handler, ...]] = ()
 
    def __new__(cls) -> "LoggerFactory":
        """Create or return the existing singleton instance.
 
        Returns:
            The single shared ``LoggerFactory`` instance.
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._ensure_log_dir()
        return cls._instance
 
    @staticmethod
    def _ensure_log_dir() -> None:
        """Create the ``logs`` directory automatically if it does not exist."""
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
 
    def _shared_handlers(self) -> tuple[logging.Handler, ...]:
        """One console and one file handler for all loggers.

        Each logger used to open logs/app.log itself. Windows cannot rename a
        file that is open elsewhere, so it was never rotated and only grew.
        """
        if not self._handlers:
            formatter = RedactingFormatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT)
            console = logging.StreamHandler(stream=sys.stdout)
            # The file keeps every DEBUG line; on the console they were 72% of
            # the tick log. AIOS_LOG_LEVEL=DEBUG brings them back.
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
        """Get a configured logger, creating and caching it on first use.
 
        Args:
            name: Logger name, typically ``__name__`` of the calling module.
            level: Minimum severity level handled by this logger
                (``logging.DEBUG``, ``INFO``, ``WARNING``, ``ERROR`` or
                ``CRITICAL``).
 
        Returns:
            A ``logging.Logger`` instance writing to both console and file.
        """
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
    """Convenience function to obtain the shared, configured singleton logger.
 
    Args:
        name: Logger name, typically ``__name__`` of the calling module.
        level: Minimum severity level handled by this logger.
 
    Returns:
        A ``logging.Logger`` instance configured to log to console and file.
    """
    return LoggerFactory().get_logger(name=name, level=level)