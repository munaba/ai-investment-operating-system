"""NotificationDispatcher: passes a notification to every configured channel."""

from __future__ import annotations

from typing import List, Protocol, runtime_checkable

from Business.notification_event import NotificationEvent


@runtime_checkable
class NotificationChannel(Protocol):
    """Anything that can send a notification event."""

    def send(self, event: NotificationEvent) -> None:
        """Send ``event``. Raise when it could not be sent."""
        ...


class NotificationDispatcher:
    """Calls the channels in list order. No retry."""

    def __init__(self, channels: List[NotificationChannel]) -> None:
        self._channels = channels

    def dispatch(self, event: NotificationEvent) -> None:
        """Send ``event`` to every channel. An error stops here: later channels do not get the
        event.
        """
        for channel in self._channels:
            channel.send(event)