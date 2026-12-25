"""Abstract base class for the services."""

from __future__ import annotations

from abc import ABC, abstractmethod

from Services.service_context import ServiceContext
from Services.service_result import ServiceResult


class BaseService(ABC):
    """Contract shared by every service."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique, human-readable name."""
        raise NotImplementedError

    @property
    @abstractmethod
    def description(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def category(self) -> str:
        """Logical group of the service, for example ``"finance"``."""
        raise NotImplementedError

    @abstractmethod
    def execute(self, context: ServiceContext) -> ServiceResult:
        """Run the service.

        Report a failure with ``ServiceResult.fail`` instead of raising.
        """
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> bool:
        """Return whether the service can work now. Must not raise."""
        raise NotImplementedError
