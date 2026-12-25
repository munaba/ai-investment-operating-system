"""TelegramNotificationChannel: sends notifications to Telegram through ``NotificationService``.

The service reads the bot token and the chat id itself.
"""

from __future__ import annotations

from typing import Any, Callable, Dict

from Business.notification_event import NotificationEvent
from Services.metadata_keys import MetadataKeys
from Services.notification_service import NotificationService, NotificationServiceError
from Services.service_context import ServiceContext

_TELEGRAM_CHANNEL_VALUE: str = "telegram"


class TelegramNotificationChannel:
    """Sends the message text of an event as it is."""

    def __init__(
        self,
        notification_service: NotificationService,
        service_context_factory: Callable[..., ServiceContext],
    ) -> None:
        """``service_context_factory`` is called with ``metadata=`` and returns the full context."""
        self._notification_service = notification_service
        self._service_context_factory = service_context_factory

    def send(self, event: NotificationEvent) -> None:
        """Send ``event.message``.

        ``NotificationService`` never raises, it returns a failed result. That failure is raised
        here, otherwise the caller would think the message was sent.
        """
        metadata: Dict[str, Any] = {
            MetadataKeys.CHANNEL: _TELEGRAM_CHANNEL_VALUE,
            MetadataKeys.MESSAGE: event.message,
        }
        context = self._service_context_factory(metadata=metadata)
        result = self._notification_service.execute(context)
        if not result.success:
            if result.error is not None:
                raise result.error
            raise NotificationServiceError(
                result.message or "Notification failed with no captured error."
            )