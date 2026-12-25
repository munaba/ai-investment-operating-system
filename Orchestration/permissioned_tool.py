"""PermissionedTool: wraps a Tool so that its permission is checked on every run.

The wrapper has the same ``name``, ``description`` and ``execute`` as the Tool, so the
registry and the Skills need no change. ``Core.composition_root`` wraps the Tools of the scan.
"""

from __future__ import annotations

from typing import Any, Optional

from Orchestration.permission_context import PermissionContext
from Orchestration.tool_permission_enforcer import authorize_tool


class PermissionedTool:
    """Calls ``authorize_tool`` before the ``execute`` of the wrapped Tool."""

    def __init__(
        self,
        wrapped_tool: Any,
        permission_context: Optional[PermissionContext] = None,
    ) -> None:
        """Without a ``permission_context`` only a read-only Tool can run."""
        self._wrapped_tool = wrapped_tool
        self._permission_context = permission_context

    @property
    def name(self) -> str:
        return self._wrapped_tool.name

    @property
    def description(self) -> str:
        return self._wrapped_tool.description

    @property
    def wrapped_tool(self) -> Any:
        return self._wrapped_tool

    @property
    def permission_context(self) -> Optional[PermissionContext]:
        return self._permission_context

    def execute(self, context: Any) -> Any:
        """Run the Tool, or raise ``ToolPermissionDenied`` before it starts."""
        authorize_tool(self._wrapped_tool, self._permission_context)
        return self._wrapped_tool.execute(context)