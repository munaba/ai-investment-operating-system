"""ToolContext: the immutable input of ``BaseTool.execute``."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from Core.exceptions import AgentError


class ToolContextError(AgentError):
    """Raised when ``parameters`` or ``metadata`` is not a mapping."""


@dataclass(frozen=True)
class ToolContext:
    """``task`` can be anything, also None. ``parameters`` and ``metadata`` become read-only copies,
    so a later change to the original dict has no effect."""

    task: Any
    parameters: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Check the field types and freeze both mappings."""
        if not isinstance(self.parameters, Mapping):
            raise ToolContextError(
                f"ToolContext requires 'parameters' to be a Mapping; "
                f"got {self.parameters!r}"
            )

        if not isinstance(self.metadata, Mapping):
            raise ToolContextError(
                f"ToolContext requires 'metadata' to be a Mapping; "
                f"got {self.metadata!r}"
            )

        object.__setattr__(
            self, "parameters", MappingProxyType(dict(self.parameters))
        )
        object.__setattr__(
            self, "metadata", MappingProxyType(dict(self.metadata))
        )

    def __hash__(self) -> int:
        """Hash by the identity of ``task``, because the fields themselves may not be hashable.

        Two contexts with equal but separate tasks are equal and still hash differently.
        """
        return hash(id(self.task))