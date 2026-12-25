"""BaseTool: the contract of a Tool, which supplies one kind of market data to a Skill."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from Orchestration.tool_result import ToolResult


class BaseTool(ABC):
    """Subclasses must define ``name``, ``description`` and ``execute``."""

    @property
    @abstractmethod
    def name(self) -> str:
        """The Tool's name."""
        raise NotImplementedError

    @property
    @abstractmethod
    def description(self) -> str:
        """The Tool's description."""
        raise NotImplementedError

    @abstractmethod
    def execute(self, context: Any) -> ToolResult:
        """Run the Tool and return a ``ToolResult``.

        This base class does no validation, no wrapping and no execution. Each Tool decides
        how it reads ``context``, normally a ``ToolContext``.
        """
        raise NotImplementedError