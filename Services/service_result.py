from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class ServiceResult:
    """The outcome of ``BaseService.execute``.

    Attributes:
        message: Short summary for people.
        data: The payload; its shape depends on the service.
        metadata: Extra context, for example the request parameters.
        execution_time_ms: Duration in milliseconds.
        error: The exception behind a failure, None on success.
    """

    success: bool
    message: str = ""
    data: Any = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    execution_time_ms: float = 0.0
    error: Optional[Exception] = None

    @classmethod
    def ok(
        cls,
        data: Any = None,
        message: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        execution_time_ms: float = 0.0,
    ) -> "ServiceResult":
        return cls(
            success=True,
            message=message,
            data=data,
            metadata=metadata or {},
            execution_time_ms=execution_time_ms,
        )

    @classmethod
    def fail(
        cls,
        error: Exception,
        message: str = "",
        metadata: Optional[Dict[str, Any]] = None,
        execution_time_ms: float = 0.0,
    ) -> "ServiceResult":
        """Build a failed result. ``message`` defaults to ``str(error)``."""
        return cls(
            success=False,
            message=message or str(error),
            data=None,
            metadata=metadata or {},
            execution_time_ms=execution_time_ms,
            error=error,
        )
