"""HealthAuditService: the read-only data behind ``python main.py scheduler status``."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

from Business.idx_market_calendar import IDXMarketCalendar
from Database.models import AuditEvent, NotificationDedupState, SchedulerJobRun
from Repository.persistence.audit_event_repository import AuditEventRepository
from Repository.persistence.notification_dedup_repository import NotificationDedupRepository
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository

DEFAULT_RECENT_EVENTS_LIMIT: int = 20


@dataclass(frozen=True)
class HealthSnapshot:
    """Stored scheduler state at one moment.

    Attributes:
        trading_date: IDX-local date (``YYYY-MM-DD``) that ``jobs`` belongs to.
        jobs: ``SchedulerJobRun`` rows of that date, ordered by job type.
        dedup_states: Every ``NotificationDedupState`` row, not only this date, so an
            operator can see whether an alert was sent today or on an earlier day.
        recent_events: Newest ``AuditEvent`` rows of all dates, newest first.
    """

    trading_date: str
    jobs: tuple = field(default_factory=tuple)
    dedup_states: tuple = field(default_factory=tuple)
    recent_events: tuple = field(default_factory=tuple)


class HealthAuditService:
    """Builds a ``HealthSnapshot`` from the scheduler, dedup and audit tables."""

    def __init__(
        self,
        scheduler_state_repository: SchedulerStateRepository,
        notification_dedup_repository: NotificationDedupRepository,
        audit_event_repository: AuditEventRepository,
        idx_market_calendar: IDXMarketCalendar,
    ) -> None:
        self._state_repo = scheduler_state_repository
        self._dedup_repo = notification_dedup_repository
        self._audit_repo = audit_event_repository
        self._calendar = idx_market_calendar

    def get_snapshot(
        self,
        *,
        trading_date: Optional[str] = None,
        now: Optional[datetime] = None,
        recent_events_limit: int = DEFAULT_RECENT_EVENTS_LIMIT,
    ) -> HealthSnapshot:
        """Build the snapshot. Tables without rows give empty fields.

        Args:
            trading_date: IDX-local ``YYYY-MM-DD``. When omitted, the IDX date of ``now``,
                computed the same way as in ``IDXDailyScheduler.tick``.
            now: Defaults to the current time. Ignored when ``trading_date`` is given.
        """
        if trading_date is None:
            moment = now if now is not None else datetime.now(timezone.utc)
            trading_date = self._calendar.local_date(moment).isoformat()

        jobs: List[SchedulerJobRun] = self._state_repo.list_for_date(trading_date)
        dedup_states: List[NotificationDedupState] = self._dedup_repo.list_all()
        recent_events: List[AuditEvent] = self._audit_repo.list_recent(limit=recent_events_limit)

        return HealthSnapshot(
            trading_date=trading_date,
            jobs=tuple(jobs),
            dedup_states=tuple(dedup_states),
            recent_events=tuple(recent_events),
        )