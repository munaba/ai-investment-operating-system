"""IDXDailyScheduler -- the calendar check behind ``scheduler idx-tick``.

Until 2026-12 this class also ran the v1 scanner during the IDX session, the
closing recap and their follow-up jobs. The v1 test ended FAIL and v1 was
retired (Docs/SIGNAL_EVALUATION.md). The backup, the dashboard publish and the
v2 retries of the same Windows task live in ``ops/hermes/aios_idx_tick.py``.

What is left: tell the caller whether today is a trading day, and alert once
when the calendar has no holidays for the year. Such a year counts as
non-trading (fail-closed), so without the alert nobody would notice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from Business.idx_market_calendar import IDXMarketCalendar
from Business.notification_dedup_policy import NotificationDedupPolicy
from Business.notification_event import NotificationEvent, NotificationEventType
from Business.notification_manager import NotificationManager
from Core.redaction import redact_secrets
from Repository.persistence.audit_event_repository import AuditEventRepository
from Repository.persistence.notification_dedup_repository import (
    STATUS_FAILED,
    STATUS_SENT,
    NotificationDedupRepository,
)


@dataclass(frozen=True)
class TickResult:
    """What one tick saw. ``session`` is a ``SESSION_*`` value of
    ``Business.idx_market_calendar``; ``trading_date`` is the WIB date."""

    now: str
    trading_date: str
    session: str
    trading_day: bool


class IDXDailyScheduler:
    """Keeps no state between calls: what was already sent is read from the
    database, so a restart never repeats an alert."""

    def __init__(
        self,
        idx_market_calendar: IDXMarketCalendar,
        notification_dedup_repository: NotificationDedupRepository,
        notification_dedup_policy: NotificationDedupPolicy,
        audit_event_repository: AuditEventRepository,
        notification_manager: NotificationManager,
    ) -> None:
        self._calendar = idx_market_calendar
        self._dedup_repo = notification_dedup_repository
        self._dedup_policy = notification_dedup_policy
        self._audit = audit_event_repository
        self._notification_manager = notification_manager

    def tick(self, now: datetime) -> TickResult:
        """Check the calendar for the timezone-aware moment ``now``."""
        local_date = self._calendar.local_date(now)
        trading_day = self._calendar.is_trading_day(local_date)
        if not trading_day and not self._calendar.covers_year(local_date.year):
            self._alert_year_not_covered(local_date.year, now)
        return TickResult(
            now=now.isoformat(),
            trading_date=local_date.isoformat(),
            session=self._calendar.session(now),
            trading_day=trading_day,
        )

    def _alert_year_not_covered(self, year: int, now: datetime) -> None:
        """Send one alert per uncovered year; a failed send is tried again on
        the next tick and never stops this one."""
        alert_type = f"calendar_year_uncovered_{year}"
        signature, timestamp = str(year), now.isoformat()
        state = self._dedup_repo.get_dedup_state(alert_type)
        if not self._dedup_policy.evaluate(state=state, new_signature=signature, now=now).should_send:
            return

        payload = {"alert_type": alert_type, "signature": signature}
        try:
            self._notification_manager.notify(
                NotificationEvent(
                    event_type=NotificationEventType.SCAN_FAILED,
                    timestamp=timestamp,
                    title=f"IDX Calendar: {year} not covered",
                    message=(
                        f"The IDX market calendar has no holiday coverage for {year}. "
                        f"Add {year} holidays via IDX_MARKET_HOLIDAYS env var. "
                        f"Until then, the scheduler will treat every day as non-trading (fail-closed)."
                    ),
                    metadata={"year": year},
                )
            )
        except Exception as exc:  # noqa: BLE001 -- Telegram or the network is down
            self._dedup_repo.record(alert_type, last_status=STATUS_FAILED, updated_at=timestamp)
            self._audit.record(
                "notification_failed", created_at=timestamp,
                payload={**payload, "error": redact_secrets(exc, limit=500)},
            )
            return
        self._dedup_repo.record(
            alert_type, last_status=STATUS_SENT, updated_at=timestamp, last_signature=signature, last_sent_at=timestamp,
        )
        self._audit.record("notification_sent", created_at=timestamp, payload=payload)
