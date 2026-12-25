"""NotificationManager: the entry point for sending a notification."""

from __future__ import annotations

from Business.notification_dispatcher import NotificationDispatcher
from Business.notification_event import NotificationEvent


class NotificationManager:
    """Hands events to the dispatcher."""

    def __init__(self, dispatcher: NotificationDispatcher) -> None:
        self._dispatcher = dispatcher

    def notify(self, event: NotificationEvent) -> None:
        """Send ``event``. Errors of a channel reach the caller."""
        self._dispatcher.dispatch(event)