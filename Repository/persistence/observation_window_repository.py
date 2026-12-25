"""Observation windows: the periods that the sustained-use review looks at.
``ObservationWindowService`` checks the dates and allows only one open window."""

from __future__ import annotations

from typing import List, Optional

from Database.models import ObservationWindow
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

STATUS_ACTIVE: str = "ACTIVE"
STATUS_CLOSED: str = "CLOSED"


class ObservationWindowRepository(BasePersistenceRepository):
    def create(
        self,
        *,
        start_at: str,
        end_at: str,
        timezone: str,
        created_at: str,
        note: Optional[str] = None,
    ) -> ObservationWindow:
        """``start_at`` and ``end_at`` are stored as the operator gave them, in ``timezone``.
        ``created_at`` is UTC."""
        result = self._execute(
            """
            INSERT INTO operator_observation_windows
                (start_at, end_at, timezone, note, status, created_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, NULL)
            """,
            (start_at, end_at, timezone, note, STATUS_ACTIVE, created_at),
        )
        window_id = result.lastrowid
        return ObservationWindow(
            window_id=window_id,
            start_at=start_at,
            end_at=end_at,
            timezone=timezone,
            note=note,
            status=STATUS_ACTIVE,
            created_at=created_at,
            closed_at=None,
        )

    def get_by_id(self, window_id: int) -> Optional[ObservationWindow]:
        result = self._execute(
            "SELECT * FROM operator_observation_windows WHERE window_id = ?",
            (window_id,),
        )
        return self._row_to_window(result.rows[0]) if result.rows else None

    def get_active(self) -> Optional[ObservationWindow]:
        """The open window, or the newest one if there are ever two."""
        result = self._execute(
            "SELECT * FROM operator_observation_windows "
            "WHERE status = ? ORDER BY window_id DESC LIMIT 1",
            (STATUS_ACTIVE,),
        )
        return self._row_to_window(result.rows[0]) if result.rows else None

    def close(self, window_id: int, *, closed_at: str) -> Optional[ObservationWindow]:
        """Returns ``None`` when the window does not exist. Does not check that it is open."""
        existing = self.get_by_id(window_id)
        if existing is None:
            return None
        self._execute(
            "UPDATE operator_observation_windows SET status = ?, closed_at = ? WHERE window_id = ?",
            (STATUS_CLOSED, closed_at, window_id),
        )
        return self.get_by_id(window_id)

    def list_all(self) -> List[ObservationWindow]:
        result = self._execute("SELECT * FROM operator_observation_windows ORDER BY window_id ASC")
        return [self._row_to_window(row) for row in result.rows]

    @staticmethod
    def _row_to_window(row) -> ObservationWindow:
        return ObservationWindow(
            window_id=row["window_id"],
            start_at=row["start_at"],
            end_at=row["end_at"],
            timezone=row["timezone"],
            note=row["note"],
            status=row["status"],
            created_at=row["created_at"],
            closed_at=row["closed_at"],
        )
