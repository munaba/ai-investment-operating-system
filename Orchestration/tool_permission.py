"""The permissions a Tool can declare in its ``permission`` attribute.

``Orchestration.tool_permission_enforcer`` checks them before a Tool runs.
"""

from __future__ import annotations

from enum import Enum

from Core.exceptions import AgentError


class ToolPermissionError(AgentError):
    """Raised when a value is not one of the known permissions."""


class ToolPermission(str, Enum):
    """What a Tool may touch. Everything except read-only needs a ``PermissionContext``."""

    READ_ONLY = "read-only"
    PAPER_EXECUTION = "paper execution"
    LIVE_EXECUTION = "live execution"
    DESTRUCTIVE_ADMIN = "destructive/admin"

    @classmethod
    def from_value(cls, value: str) -> "ToolPermission":
        """Accept a member or its text value. Case and outer spaces do not matter."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            raise ToolPermissionError(
                f"ToolPermission requires a str value; got {value!r}"
            )
        normalized = value.strip().lower()
        for permission in cls:
            if normalized == permission.value:
                return permission
        raise ToolPermissionError(
            f"Unknown tool permission: {value!r}"
        )
