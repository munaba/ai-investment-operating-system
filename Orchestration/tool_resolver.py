"""ToolResolver: finds a Tool by its exact name. Skills use ``resolve`` as ``_resolve_tool``."""



from __future__ import annotations

from typing import Any

from Core.exceptions import AgentError
from Orchestration.tool_registry import ToolRegistry


class ToolResolverError(AgentError):
    """Raised for a wrong ``tool_registry`` or an empty name.

    A name that is not registered raises ``ToolRegistryError`` from the registry instead.
    """


class ToolResolver:
    """Looks names up in one ``ToolRegistry``."""

    def __init__(self, tool_registry: ToolRegistry) -> None:
        if tool_registry is None or not isinstance(tool_registry, ToolRegistry):
            raise ToolResolverError(
                f"ToolResolver() requires 'tool_registry' to be a "
                f"ToolRegistry instance; got {tool_registry!r}"
            )

        self._tool_registry = tool_registry

    def resolve(self, tool_name: str) -> Any:
        """Return the Tool that is registered as ``tool_name``."""
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ToolResolverError(
                f"ToolResolver.resolve requires 'tool_name' to be a "
                f"non-empty str; got {tool_name!r}"
            )

        return self._tool_registry.get(tool_name)