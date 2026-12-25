"""Checks the permission a Tool declares before the Tool runs.

A Tool without a ``permission`` attribute counts as read-only and is always allowed, so a
Tool that can change something must declare one. Every other permission is denied unless a
``PermissionContext`` grants it.
"""

from __future__ import annotations

from typing import Any, Optional

from Core.exceptions import AgentError
from Orchestration.permission_context import PermissionContext
from Orchestration.tool_permission import ToolPermission


class ToolPermissionDenied(AgentError):
    """Raised when the permission of a Tool is not granted."""


def permission_for_tool(tool: Any) -> ToolPermission:
    raw = getattr(tool, "permission", ToolPermission.READ_ONLY)
    return ToolPermission.from_value(raw)


def authorize_tool(
    tool: Any,
    permission_context: Optional[PermissionContext] = None,
) -> ToolPermission:
    """Return the permission of ``tool``, or raise ``ToolPermissionDenied``.

    Without a ``permission_context`` only read-only Tools pass.
    """
    permission = permission_for_tool(tool)

    if permission is ToolPermission.READ_ONLY:
        return permission

    if permission is ToolPermission.PAPER_EXECUTION:
        granted = bool(
            permission_context is not None
            and permission_context.paper_execution_allowed
        )
    elif permission is ToolPermission.LIVE_EXECUTION:
        granted = bool(
            permission_context is not None
            and permission_context.live_execution_allowed
        )
    elif permission is ToolPermission.DESTRUCTIVE_ADMIN:
        granted = bool(
            permission_context is not None
            and permission_context.destructive_admin_allowed
        )
    else:
        granted = False

    if not granted:
        raise ToolPermissionDenied(
            f"Tool execution denied: {permission.value}"
        )
    return permission


class PermissionedToolInvoker:
    """Checks the permission of a Tool, then runs it."""

    def execute(
        self,
        tool: Any,
        context: Any,
        permission_context: Optional[PermissionContext] = None,
    ) -> Any:
        authorize_tool(tool, permission_context)
        return tool.execute(context)