"""SkillResult: the immutable outcome of ``BaseSkill.execute``."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Optional

from Core.exceptions import AgentError


class SkillResultError(AgentError):
    """Raised when a ``SkillResult`` gets a field of the wrong type."""


@dataclass(frozen=True)
class SkillResult:
    """``output`` can be anything. ``metadata`` becomes a read-only copy."""

    success: bool
    output: Any = None
    error: Optional[str] = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Check the field types and freeze ``metadata``."""
        if not isinstance(self.success, bool):
            raise SkillResultError(
                f"SkillResult requires 'success' to be a bool; got "
                f"{self.success!r}"
            )

        if self.error is not None and not isinstance(self.error, str):
            raise SkillResultError(
                f"SkillResult requires 'error' to be a str or None; "
                f"got {self.error!r}"
            )

        if not isinstance(self.metadata, Mapping):
            raise SkillResultError(
                f"SkillResult requires 'metadata' to be a Mapping; "
                f"got {self.metadata!r}"
            )

        object.__setattr__(
            self, "metadata", MappingProxyType(dict(self.metadata))
        )

    def __hash__(self) -> int:
        """Leaves out ``output`` and ``metadata``, which may not be hashable."""
        return hash((self.success, self.error))