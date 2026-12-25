"""BaseSkill: the contract of a Skill, one analysis step of the scan.

A Skill gets a context and returns a ``SkillResult``. It reaches market data only through Tools.
``execute_tool`` needs ``self._resolve_tool``: ``Core.composition_root`` sets it on
``MarketAnalysisSkill``, which hands it on to every ``TextAnalysisSkill`` it creates.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from Core.exceptions import AgentError
from Orchestration.skill_result import SkillResult
from Orchestration.tool_invocation import ToolInvocation
from Orchestration.tool_result import ToolResult


class SkillError(AgentError):
    """Raised when a Skill calls a Tool but ``_resolve_tool`` was never set."""


class BaseSkill(ABC):
    """Subclasses must define ``name``, ``description`` and ``execute``."""

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def description(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def execute(self, context: Any) -> SkillResult:
        """Run the Skill. ``context`` is normally a ``SkillContext``; nothing here checks it."""
        raise NotImplementedError

    def execute_tool(self, tool_name: Any, context: Any) -> ToolResult:
        """Run the Tool registered as ``tool_name`` with ``context``.

        Raises:
            SkillError: if ``_resolve_tool`` was never set.
            ToolInvocationError: if ``tool_name`` is not a non-empty str.
            Exception: any error of the resolver or the Tool, unchanged.
        """
        if not hasattr(self, "_resolve_tool"):
            raise SkillError(
                "BaseSkill.execute_tool() requires '_resolve_tool' to "
                "have been injected (no ToolResolver was ever "
                "supplied by the Executor)"
            )

        # Built only for its check: a bad tool_name raises ToolInvocationError.
        ToolInvocation(
            tool_name=tool_name,
            context=context,
            metadata={}
        )

        tool = self._resolve_tool(tool_name)

        return tool.execute(context)

    def execute_tool_result(self, tool_name: Any, context: Any) -> SkillResult:
        """Like ``execute_tool``, but return the outcome as a ``SkillResult``.

        ``SkillResult`` accepts only a str or None as ``error``, so a Tool that puts anything else
        there raises ``SkillResultError`` here.
        """
        tool_result = self.execute_tool(tool_name, context)

        result = SkillResult(
            success=tool_result.success,
            output=tool_result.output,
            error=tool_result.error,
            metadata=tool_result.metadata,
        )
        return result