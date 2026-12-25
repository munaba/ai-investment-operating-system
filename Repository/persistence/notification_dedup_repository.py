"""The last notification of each ``alert_type``, so that a restart does not send it again.
``NotificationDedupPolicy`` decides whether to send.

``record`` overwrites the whole row. After a send that failed or was suppressed, pass the old
``last_signature`` and ``last_sent_at`` along, or the last real send is forgotten.
"""

from __future__ import annotations

from typing import List, Optional

from Business.notification_dedup_policy import DedupState
from Database.models import NotificationDedupState
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

#: Result of the last evaluation. A ``SUPPRESSED`` or ``FAILED`` row can still hold the signature of
#: an earlier send.
STATUS_SENT: str = "SENT"
STATUS_SUPPRESSED: str = "SUPPRESSED"
STATUS_FAILED: str = "FAILED"


class NotificationDedupRepository(BasePersistenceRepository):
    def get(self, alert_type: str) -> Optional[NotificationDedupState]:
        result = self._execute(
            "SELECT * FROM notification_dedup_state WHERE alert_type = ?",
            (alert_type,),
        )
        return self._row_to_state(result.rows[0]) if result.rows else None

    def get_dedup_state(self, alert_type: str) -> Optional[DedupState]:
        """The row in the form that ``NotificationDedupPolicy.evaluate`` takes."""
        row = self.get(alert_type)
        if row is None:
            return None
        return DedupState(
            alert_type=row.alert_type,
            last_signature=row.last_signature,
            last_sent_at=row.last_sent_at,
        )

    def record(
        self,
        alert_type: str,
        *,
        last_status: str,
        updated_at: str,
        last_signature: Optional[str] = None,
        last_sent_at: Optional[str] = None,
    ) -> NotificationDedupState:
        """``last_signature`` and ``last_sent_at`` describe the last alert that was really sent."""
        if self.get(alert_type) is None:
            self._execute(
                """
                INSERT INTO notification_dedup_state
                    (alert_type, last_signature, last_sent_at, last_status, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (alert_type, last_signature, last_sent_at, last_status, updated_at),
            )
        else:
            self._execute(
                """
                UPDATE notification_dedup_state
                SET last_signature = ?, last_sent_at = ?, last_status = ?, updated_at = ?
                WHERE alert_type = ?
                """,
                (last_signature, last_sent_at, last_status, updated_at, alert_type),
            )
        return NotificationDedupState(
            alert_type=alert_type,
            last_signature=last_signature,
            last_sent_at=last_sent_at,
            last_status=last_status,
            updated_at=updated_at,
        )

    def list_all(self) -> List[NotificationDedupState]:
        result = self._execute(
            "SELECT * FROM notification_dedup_state ORDER BY alert_type ASC"
        )
        return [self._row_to_state(row) for row in result.rows]

    @staticmethod
    def _row_to_state(row) -> NotificationDedupState:
        return NotificationDedupState(
            alert_type=row["alert_type"],
            last_signature=row["last_signature"],
            last_sent_at=row["last_sent_at"],
            last_status=row["last_status"],
            updated_at=row["updated_at"],
        )