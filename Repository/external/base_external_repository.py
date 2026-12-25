from __future__ import annotations

import inspect
import random
import time
from typing import Any, Callable, TypeVar

from Core.exceptions import RepositoryError
from Repository.base_repository import BaseRepository

_T = TypeVar("_T")


def _status_code(exc: BaseException) -> int | None:
    """Extract HTTP status code from an exception, if any."""
    import urllib.error  # noqa: PLC0415

    for obj in (getattr(exc, "response", None), exc):
        code = getattr(obj, "status_code", None)
        if isinstance(code, int):
            return code
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code
    return None


class BaseExternalRepository(BaseRepository):
    """Base for data from an outside service. Subclasses make every request through ``_call``."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def _call(
        self,
        func: Callable[..., _T],
        *args: Any,
        timeout: float | None = 30.0,
        max_attempts: int = 3,
        backoff_base: float = 2.0,
        **kwargs: Any,
    ) -> _T:
        """Call ``func`` and return its result. Raises ``RepositoryError`` when it fails.

        Only network errors, timeouts and HTTP 408, 429 and 5xx are tried again.

        Args:
            timeout: Seconds. Passed on only when ``func`` declares a ``timeout`` parameter, so a
                function that hides it has to set its own.
            backoff_base: Waits 1, 2, 4... seconds between the attempts, plus up to 30%.
        """
        sig = inspect.signature(func)
        if "timeout" in sig.parameters and "timeout" not in kwargs and timeout is not None:
            kwargs["timeout"] = timeout

        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            if attempt > 0:
                backoff = backoff_base ** (attempt - 1)
                jitter = 1.0 + random.uniform(0.0, 0.3)
                time.sleep(backoff * jitter)

            try:
                return func(*args, **kwargs)
            except RepositoryError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc

                if not self._is_transient(exc):
                    raise RepositoryError(
                        f"External call failed permanently: {getattr(func, "__name__", func)!r}",
                        details={"error": str(exc)},
                    ) from exc

                if attempt == max_attempts - 1:
                    break

        raise RepositoryError(
            f"External call failed after {max_attempts} attempts: {getattr(func, "__name__", func)!r}",
            details={"error": str(last_exc)},
        ) from last_exc

    @staticmethod
    def _is_transient(exc: Exception) -> bool:
        """Whether another attempt can help. The order of the checks matters."""
        import errno  # noqa: PLC0415
        import http.client  # noqa: PLC0415
        import socket  # noqa: PLC0415
        import urllib.error  # noqa: PLC0415

        _PERMANENT_OS_ERRORS = (  # noqa: N806
            FileNotFoundError,
            PermissionError,
            IsADirectoryError,
            NotADirectoryError,
            FileExistsError,
        )
        _TRANSIENT_TYPES = (  # noqa: N806
            TimeoutError,
            ConnectionError,
            socket.timeout,
            socket.gaierror,
            http.client.RemoteDisconnected,
        )
        _TRANSIENT_ERRNOS = {  # noqa: N806
            errno.ENETUNREACH,
            errno.EHOSTUNREACH,
            errno.ENETDOWN,
            errno.ETIMEDOUT,
        }

        # A status code says more than the error type: a 404 HTTPError is permanent.
        status = _status_code(exc)
        if status is not None:
            return status in (408, 429) or 500 <= status <= 599

        # These are OSErrors too, but another attempt cannot fix them.
        if isinstance(exc, _PERMANENT_OS_ERRORS):
            return False

        # URLError wraps the real error in .reason.
        if isinstance(exc, urllib.error.URLError):
            reason = exc.reason
            if isinstance(reason, BaseException):
                return BaseExternalRepository._is_transient(reason)
            return False

        if isinstance(exc, _TRANSIENT_TYPES):
            return True

        if isinstance(exc, OSError) and exc.errno in _TRANSIENT_ERRNOS:
            return True

        return False
