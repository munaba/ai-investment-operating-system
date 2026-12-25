"""ObservationWindowService: opens and closes the period that a sustained-use review covers.

The operator chooses the period. The code never picks one, and only one window can
be active at a time.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from Database.models import ObservationWindow
from Repository.persistence.observation_window_repository import (
    STATUS_ACTIVE,
    ObservationWindowRepository,
)


class ObservationWindowService:
    """Opens, reads and closes observation windows."""

    def __init__(self, window_repository: ObservationWindowRepository) -> None:
        self._window_repository = window_repository

    def open(
        self,
        *,
        start_at: str,
        end_at: str,
        timezone_name: str,
        note: Optional[str] = None,
    ) -> ObservationWindow:
        """Open a new window and store the values exactly as given.

        Args:
            start_at: ISO-8601 date and time, for example ``"2026-08-01T00:00:00"``.
            end_at: Same format, later than ``start_at``.
            timezone_name: Timezone of both times, for example ``"Asia/Jakarta"``.

        Raises:
            ValueError: If the timezone is empty, a time is not ISO-8601, ``end_at`` is not
                after ``start_at``, or another window is still active.
            RepositoryError: If the database fails.
        """
        if not timezone_name or not timezone_name.strip():
            raise ValueError("timezone_name is required and must be non-empty.")

        start_dt = self._parse_datetime(start_at, "start_at")
        end_dt = self._parse_datetime(end_at, "end_at")
        if (start_dt.tzinfo is None) != (end_dt.tzinfo is None):
            raise ValueError("start_at and end_at must both have a UTC offset, or neither.")
        if end_dt <= start_dt:
            raise ValueError(f"end_at ({end_at!r}) must be strictly after start_at ({start_at!r}).")

        existing_active = self._window_repository.get_active()
        if existing_active is not None:
            raise ValueError(
                f"An observation window is already ACTIVE (window_id={existing_active.window_id}, "
                f"opened {existing_active.created_at}). Close it explicitly before opening another."
            )

        created_at = datetime.now(timezone.utc).isoformat()
        return self._window_repository.create(
            start_at=start_at,
            end_at=end_at,
            timezone=timezone_name,
            created_at=created_at,
            note=note,
        )

    def get_current(self) -> Optional[ObservationWindow]:
        """Return the active window, or None."""
        return self._window_repository.get_active()

    def close(self, window_id: Optional[int] = None) -> ObservationWindow:
        """Close ``window_id``, or the active window when it is omitted.

        Raises:
            ValueError: If there is no such window or it is not active.
            RepositoryError: If the database fails.
        """
        if window_id is None:
            active = self._window_repository.get_active()
            if active is None:
                raise ValueError("No observation window is currently ACTIVE to close.")
            window_id = active.window_id

        target = self._window_repository.get_by_id(window_id)
        if target is None:
            raise ValueError(f"No observation window exists with window_id={window_id}.")
        if target.status != STATUS_ACTIVE:
            raise ValueError(f"Observation window {window_id} is already {target.status}, not ACTIVE.")

        closed_at = datetime.now(timezone.utc).isoformat()
        updated = self._window_repository.close(window_id, closed_at=closed_at)
        assert updated is not None  # checked above, and windows are never deleted
        return updated

    def list_all(self) -> List[ObservationWindow]:
        """Return every window, oldest first."""
        return self._window_repository.list_all()

    @staticmethod
    def _parse_datetime(value: str, field_name: str) -> datetime:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} must be a valid ISO-8601 date/time, got {value!r}.") from exc
