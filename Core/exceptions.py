from __future__ import annotations
 
from typing import Any, Dict, Optional
 
 
class AgentError(Exception):
    """Base class of every AIOS error. ``str()`` adds ``details`` to the message."""
 
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.message: str = message
        self.details: Dict[str, Any] = details or {}
 
    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | details={self.details}"
        return self.message
 
    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(message={self.message!r}, details={self.details!r})"
 
 
class ProviderError(AgentError):
    """An outside service failed. Nothing raises this at the moment."""
 
 
class DatabaseError(AgentError):
    """A database operation failed: connection, query, migration or constraint."""
 
 
class ConfigurationError(AgentError):
    """A setting is missing or not valid."""
 
 
class ToolError(AgentError):
    """A tool failed. Nothing raises this at the moment."""
 
 
class RepositoryError(AgentError):
    """A repository could not read or write its data. Callers catch only this and do not need to
    know which library or database failed."""


class ValidationError(AgentError):
    """Input or stored data is not valid."""


class BootstrapError(AgentError):
    """A step of ``Core.bootstrap`` failed. ``step`` is its name, ``original`` the cause."""

    def __init__(self, step: str, original: Exception) -> None:
        super().__init__(f"bootstrap step '{step}' failed: {original}", details={"step": step})
        self.step: str = step
        self.original: Exception = original