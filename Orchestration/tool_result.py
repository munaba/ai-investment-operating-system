"""ToolResult: the immutable outcome of ``BaseTool.execute``."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from Core.exceptions import AgentError


class ToolResultError(AgentError):
    """Raised when ``success`` is not a bool or ``metadata`` is not a mapping."""


@dataclass(frozen=True)
class ToolResult:
    """``output`` and ``error`` can be anything, but ``BaseSkill.execute_tool_result`` needs a str
    or None as ``error``. ``metadata`` becomes a read-only copy."""

    success: bool
    output: Any
    error: Any
    metadata: Mapping[str, Any]

    def __post_init__(self) -> None:
        """Check the field types and freeze ``metadata``."""
        if not isinstance(self.success, bool):
            raise ToolResultError(
                f"ToolResult requires 'success' to be a bool; got "
                f"{self.success!r}"
            )

        if not isinstance(self.metadata, Mapping):
            raise ToolResultError(
                f"ToolResult requires 'metadata' to be a Mapping; "
                f"got {self.metadata!r}"
            )

        object.__setattr__(
            self, "metadata", MappingProxyType(dict(self.metadata))
        )

    def __hash__(self) -> int:
        """Uses only ``success``; the other fields may not be hashable."""
        return hash(self.success)