"""NotificationDedupPolicy: send an alert again, or keep quiet?

An alert is held back when it says the same as the last one that was sent, or when the last one
of its type is too recent. The second rule stops a flapping data source from sending a message at
every tick. The caller loads the old state and stores the new one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

SEND: str = "SEND"
SUPPRESS_NO_CHANGE: str = "SUPPRESS_NO_CHANGE"
SUPPRESS_RATE_LIMITED: str = "SUPPRESS_RATE_LIMITED"


@dataclass(frozen=True)
class DedupState:
    """What was last sent for one ``alert_type``. ``None`` means never."""

    alert_type: str
    last_signature: Optional[str]
    last_sent_at: Optional[str]


@dataclass(frozen=True)
class DedupDecision:
    """The verdict, with a reason for the audit log."""

    action: str
    should_send: bool
    reason: str


def _parse_iso8601(value: str) -> datetime:
    from datetime import timezone as _timezone

    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_timezone.utc)
    return parsed


@dataclass(frozen=True)
class NotificationDedupPolicy:
    """Decides about one alert.

    ``min_interval_seconds`` is the shortest time between two alerts of the same type, also when
    the content changed. 0 turns this limit off.
    """

    min_interval_seconds: float

    def evaluate(
        self,
        *,
        state: Optional[DedupState],
        new_signature: str,
        now: datetime,
    ) -> DedupDecision:
        """Decide whether to send an alert now.

        Args:
            state: what was sent before, ``None`` for a new alert type.
            new_signature: a short text for what the alert would say, for example a hash. An
                equal signature means nothing changed.
            now: timezone-aware.
        """
        if state is None or state.last_signature is None:
            return DedupDecision(
                action=SEND,
                should_send=True,
                reason="no prior alert of this type has ever been sent",
            )

        if new_signature == state.last_signature:
            return DedupDecision(
                action=SUPPRESS_NO_CHANGE,
                should_send=False,
                reason="signature unchanged since the last sent alert",
            )

        if state.last_sent_at is not None and self.min_interval_seconds > 0:
            elapsed = (now - _parse_iso8601(state.last_sent_at)).total_seconds()
            if elapsed < self.min_interval_seconds:
                return DedupDecision(
                    action=SUPPRESS_RATE_LIMITED,
                    should_send=False,
                    reason=(
                        f"signature changed but only {elapsed:.0f}s elapsed "
                        f"since the last send (< {self.min_interval_seconds:.0f}s "
                        f"rate limit)"
                    ),
                )

        return DedupDecision(
            action=SEND,
            should_send=True,
            reason="signature changed and rate-limit window has elapsed",
        )


#: 30 minutes: a flapping source sends at most two messages an hour, and a recovery is still
#: reported in the same trading session.
DEFAULT_MIN_INTERVAL_SECONDS: float = 1800.0


def load_notification_dedup_policy(env_get=None) -> NotificationDedupPolicy:
    """Read ``NOTIFICATION_MIN_INTERVAL_SECONDS``. A missing or negative value gives the default."""
    if env_get is None:
        from Core.config import config as _config

        env_get = _config.get_float
    interval = env_get("NOTIFICATION_MIN_INTERVAL_SECONDS", DEFAULT_MIN_INTERVAL_SECONDS)
    if interval is None or interval < 0:
        interval = DEFAULT_MIN_INTERVAL_SECONDS
    return NotificationDedupPolicy(min_interval_seconds=float(interval))