from __future__ import annotations

from abc import ABC, abstractmethod


class BaseRepository(ABC):
    """Base of all repositories. They read and store data and hold no business rules. Errors of the
    database or of an outside service reach the caller as ``RepositoryError``."""

    @abstractmethod
    def health_check(self) -> bool:
        """Whether the repository can work now. Must not raise: a failure is ``False``."""
        raise NotImplementedError