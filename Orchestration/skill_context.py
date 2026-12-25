"""SkillContext: the immutable input of ``BaseSkill.execute``."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional

from Core.exceptions import AgentError


class SkillContextError(AgentError):
    """Raised when a ``SkillContext`` gets a field of the wrong type."""


@dataclass(frozen=True)
class SkillContext:
    """``task`` can be anything, also None. ``parameters`` and ``metadata`` become read-only copies,
    so a later change to the original dict has no effect. ``tool_context_factory`` is only passed
    along; no Skill calls it."""

    task: Any
    parameters: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    tool_context_factory: Optional[Callable[..., Any]] = None

    def __post_init__(self) -> None:
        """Check the field types and freeze both mappings."""
        if not isinstance(self.parameters, Mapping):
            raise SkillContextError(
                f"SkillContext requires 'parameters' to be a Mapping; "
                f"got {self.parameters!r}"
            )

        if not isinstance(self.metadata, Mapping):
            raise SkillContextError(
                f"SkillContext requires 'metadata' to be a Mapping; "
                f"got {self.metadata!r}"
            )

        if self.tool_context_factory is not None and not callable(
            self.tool_context_factory
        ):
            raise SkillContextError(
                f"SkillContext requires 'tool_context_factory' to be "
                f"None or callable; got {self.tool_context_factory!r}"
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