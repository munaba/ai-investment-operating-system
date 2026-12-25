"""Task: an immutable unit of work. ``WatchlistScanner`` creates one for each ticker."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from types import MappingProxyType
from typing import Any, Mapping
from uuid import uuid4

from Core.exceptions import AgentError


class TaskError(AgentError):
    """Raised when a ``Task`` gets a wrong or empty field."""

    pass


class TaskStatus(Enum):
    """The states a ``Task`` can report. A ``Task`` never changes its own status."""

    PENDING = auto()
    RUNNING = auto()
    COMPLETED = auto()
    FAILED = auto()
    CANCELLED = auto()


@dataclass(frozen=True)
class Task:
    """``task_id`` is a new UUID unless one is given. ``metadata`` becomes a read-only copy. The
    scan puts the symbols there."""

    name: str
    description: str
    status: TaskStatus = TaskStatus.PENDING
    metadata: Mapping[str, Any] = field(default_factory=dict)
    task_id: str = field(default_factory=lambda: str(uuid4()))

    def __post_init__(self) -> None:
        """Check every field and freeze ``metadata``. Only ``description`` may be empty."""
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise TaskError(
                f"Task requires a non-empty str 'task_id'; got "
                f"{self.task_id!r}"
            )

        if not isinstance(self.name, str) or not self.name.strip():
            raise TaskError(
                f"Task requires a non-empty str 'name'; got {self.name!r}"
            )

        if not isinstance(self.description, str):
            raise TaskError(
                f"Task requires 'description' to be a str; got "
                f"{self.description!r}"
            )

        if not isinstance(self.status, TaskStatus):
            raise TaskError(
                f"Task requires 'status' to be a TaskStatus member; got "
                f"{self.status!r}"
            )

        if not isinstance(self.metadata, Mapping):
            raise TaskError(
                f"Task requires 'metadata' to be a Mapping; got "
                f"{self.metadata!r}"
            )

        object.__setattr__(
            self, "metadata", MappingProxyType(dict(self.metadata))
        )

    def __hash__(self) -> int:
        """``metadata`` is not hashable, and equal tasks always share a ``task_id``."""
        return hash(self.task_id)