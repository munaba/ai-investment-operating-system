"""PermissionContext: which kinds of risky Tools may run. ``authorize_tool`` reads it.

``Core.composition_root`` builds it with the defaults, so only read-only Tools can run.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionContext:
    """One flag for each ``ToolPermission`` except read-only. False blocks those Tools."""

    paper_execution_allowed: bool = False
    live_execution_allowed: bool = False
    destructive_admin_allowed: bool = False