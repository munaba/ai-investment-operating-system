"""Append-only log of events, for example ``notification_sent`` and ``notification_failed`` from
``IDXDailyScheduler``."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from Core.redaction import redact_secrets
from Database.models import AuditEvent
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class AuditEventRepository(BasePersistenceRepository):
    def record(
        self,
        event_type: str,
        *,
        created_at: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> AuditEvent:
        """Append one event. ``payload`` is stored as JSON, ``created_at`` is ISO-8601."""
        # A payload can hold error text with credentials. Redact here, so no caller can forget.
        payload_text = redact_secrets(json.dumps(payload)) if payload is not None else None
        result = self._execute(
            "INSERT INTO audit_events (event_type, payload, created_at) VALUES (?, ?, ?)",
            (event_type, payload_text, created_at),
        )
        return AuditEvent(
            id=result.lastrowid,
            event_type=event_type,
            payload=payload_text,
            created_at=created_at,
        )

    def list_recent(self, limit: int = 50) -> List[AuditEvent]:
        """Newest first."""
        result = self._execute(
            "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [self._row_to_event(row) for row in result.rows]

    def list_all(self) -> List[AuditEvent]:
        result = self._execute("SELECT * FROM audit_events ORDER BY id ASC")
        return [self._row_to_event(row) for row in result.rows]

    def list_by_event_type(self, event_type: str, limit: int = 50) -> List[AuditEvent]:
        """Newest first."""
        result = self._execute(
            "SELECT * FROM audit_events WHERE event_type = ? ORDER BY id DESC LIMIT ?",
            (event_type, limit),
        )
        return [self._row_to_event(row) for row in result.rows]

    def list_evidence_analysis_history(self, days: int = 30, limit: int = 100) -> List[AuditEvent]:
        """Successful ``evidence_profile_analysis`` jobs of the last ``days`` days, newest first.
        Nothing in the program records this job type at the moment."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        result = self._execute(
            "SELECT * FROM audit_events WHERE created_at >= ? AND event_type = 'job_succeeded' "
            "AND json_extract(payload, '$.job_type') = 'evidence_profile_analysis' "
            "ORDER BY created_at DESC LIMIT ?",
            (cutoff, limit),
        )
        return [self._row_to_event(row) for row in result.rows]

    @staticmethod
    def _row_to_event(row) -> AuditEvent:
        return AuditEvent(
            id=row["id"],
            event_type=row["event_type"],
            payload=row["payload"],
            created_at=row["created_at"],
        )