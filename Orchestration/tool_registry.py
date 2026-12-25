"""ToolRegistry: Tools by name, in memory. It never runs or checks the Tools it holds."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from Core.exceptions import AgentError


class ToolRegistryError(AgentError):
    """Raised for an empty or duplicate name, a None Tool, or a name that is not registered."""


class ToolRegistry:
    """Each instance has its own Tools; there is no global registry."""

    def __init__(self) -> None:
        self._tools: Dict[str, Any] = {}

    def register(self, name: str, tool: Any) -> None:
        """Add ``tool``. A name that is already taken raises ``ToolRegistryError``."""
        if not isinstance(name, str) or not name.strip():
            raise ToolRegistryError(
                f"ToolRegistry.register requires a non-empty str "
                f"'name'; got {name!r}"
            )

        if tool is None:
            raise ToolRegistryError(
                "ToolRegistry.register requires 'tool' to be not "
                "None."
            )

        if name in self._tools:
            raise ToolRegistryError(
                f"ToolRegistry.register: a tool is already "
                f"registered under name={name!r} -- duplicate "
                f"registration is not allowed.",
                details={"name": name},
            )

        self._tools[name] = tool

    def unregister(self, name: str) -> None:
        """Remove a Tool. An unknown name raises ``ToolRegistryError``."""
        if name not in self._tools:
            raise ToolRegistryError(
                f"ToolRegistry.unregister: no tool registered "
                f"under name={name!r}.",
                details={"name": name},
            )

        del self._tools[name]

    def get(self, name: str) -> Any:
        """Return the Tool. An unknown name raises ``ToolRegistryError``."""
        if name not in self._tools:
            raise ToolRegistryError(
                f"ToolRegistry.get: no tool registered under "
                f"name={name!r}.",
                details={"name": name},
            )

        return self._tools[name]

    def has(self, name: str) -> bool:
        return name in self._tools

    def list(self) -> Tuple[str, ...]:
        """Return the names in the order they were added."""
        return tuple(self._tools.keys())