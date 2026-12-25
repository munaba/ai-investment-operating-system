"""ToolInvocation: a checked request to run a Tool.

``BaseSkill.execute_tool`` builds one only to reject a bad tool name.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from Core.exceptions import AgentError


class ToolInvocationError(AgentError):
    """Raised for a ``tool_name`` that is not a non-empty str, or a bad ``metadata``."""


@dataclass(frozen=True)
class ToolInvocation:
    """``context`` can be anything. ``metadata`` becomes a read-only copy."""

    tool_name: str
    context: Any
    metadata: Mapping[str, Any]

    def __post_init__(self) -> None:
        """Check ``tool_name`` and ``metadata``, and freeze ``metadata``."""
        if not isinstance(self.tool_name, str):
            raise ToolInvocationError(
                f"ToolInvocation requires 'tool_name' to be a str; got "
                f"{self.tool_name!r}"
            )

        if not self.tool_name.strip():
            raise ToolInvocationError(
                "ToolInvocation requires 'tool_name' to be non-empty and "
                "not whitespace-only"
            )

        if not isinstance(self.metadata, Mapping):
            raise ToolInvocationError(
                f"ToolInvocation requires 'metadata' to be a Mapping; "
                f"got {self.metadata!r}"
            )

        object.__setattr__(
            self, "metadata", MappingProxyType(dict(self.metadata))
        )

    def __hash__(self) -> int:
        """Leaves out ``context`` and ``metadata``, which may not be hashable."""
        return hash(self.tool_name)