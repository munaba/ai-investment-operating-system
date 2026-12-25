from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional, Tuple

from Core.exceptions import AgentError
from Core.logger import get_logger
from Core.redaction import redact_secrets
from Services.base_service import BaseService
from Services.service_context import ServiceContext
from Services.service_result import ServiceResult
from Services.metadata_keys import MetadataKeys

logger = get_logger(__name__)

DISCORD_CHANNEL: str = "discord"
TELEGRAM_CHANNEL: str = "telegram"
SUPPORTED_CHANNELS: frozenset = frozenset({DISCORD_CHANNEL, TELEGRAM_CHANNEL})

#: Seconds, for every outbound HTTP call.
_REQUEST_TIMEOUT_SECONDS: int = 10

_DISCORD_SUCCESS_STATUS_CODES: frozenset = frozenset({200, 204})


class NotificationServiceError(AgentError):
    """Sending failed. ``NotificationService.execute`` turns it into a failed result."""


class NotificationService(BaseService):
    """Sends one message through a Discord webhook or the Telegram Bot API.

    ``http_client`` replaces ``requests`` in tests; it needs a compatible ``post``.
    """

    def __init__(self, http_client: Optional[Any] = None) -> None:
        self._http_client: Optional[Any] = http_client

    @property
    def name(self) -> str:
        return "notification_service"

    @property
    def description(self) -> str:
        return "Sends notifications via Discord webhook or Telegram Bot API."

    @property
    def category(self) -> str:
        return "notification"

    def _get_http_client(self) -> Any:
        if self._http_client is not None:
            return self._http_client
        try:
            import requests
        except ImportError as exc:
            raise NotificationServiceError(
                "requests is not installed. Install it with 'pip install requests'.",
                details={"error": str(exc)},
            ) from exc
        return requests

    def execute(self, context: ServiceContext) -> ServiceResult:
        """Send the message described by the metadata. Never raises.

        Metadata keys: ``channel`` ("discord" or "telegram") and ``message`` are required,
        ``title`` and ``image_path`` (a local file) are optional. Discord needs
        ``webhook_url``. Telegram needs ``telegram_bot_token`` and ``telegram_chat_id``.
        The result data holds ``channel``, ``status`` and ``response``.
        """
        started_at = time.monotonic()
        try:
            channel = self._resolve_channel(context)
            message = self._resolve_message(context)
            title = self._resolve_optional_str(context, MetadataKeys.TITLE)
            image_path = self._resolve_optional_str(context, MetadataKeys.IMAGE_PATH)

            http_client = self._get_http_client()

            if channel == DISCORD_CHANNEL:
                webhook_url = self._require_credential(context, MetadataKeys.WEBHOOK_URL, channel)
                status, response = self._send_discord(
                    http_client, webhook_url, message, title, image_path
                )
            else:
                bot_token = self._require_credential(context, MetadataKeys.TELEGRAM_BOT_TOKEN, channel)
                chat_id = self._require_credential(context, MetadataKeys.TELEGRAM_CHAT_ID, channel)
                status, response = self._send_telegram(
                    http_client, bot_token, chat_id, message, title, image_path
                )

            elapsed_ms = (time.monotonic() - started_at) * 1000
            return ServiceResult.ok(
                data={MetadataKeys.CHANNEL: channel, "status": status, "response": response},
                message=f"Notification sent via {channel}.",
                execution_time_ms=elapsed_ms,
            )
        except NotificationServiceError as exc:
            elapsed_ms = (time.monotonic() - started_at) * 1000
            logger.warning(f"NotificationService.execute failed: {exc}")
            return ServiceResult.fail(exc, execution_time_ms=elapsed_ms)
        except Exception as exc:  # noqa: BLE001 - normalize any unexpected failure
            elapsed_ms = (time.monotonic() - started_at) * 1000
            wrapped = NotificationServiceError(
                "Unexpected error while sending notification", details={"error": str(exc)}
            )
            logger.error(f"NotificationService.execute unexpected error: {exc}")
            return ServiceResult.fail(wrapped, execution_time_ms=elapsed_ms)

    @staticmethod
    def _resolve_channel(context: ServiceContext) -> str:
        channel = context.get_metadata(MetadataKeys.CHANNEL)
        if not isinstance(channel, str) or not channel.strip():
            raise NotificationServiceError(
                "channel must be a non-empty string", details={"channel": channel}
            )
        normalized = channel.strip().lower()
        if normalized not in SUPPORTED_CHANNELS:
            raise NotificationServiceError(
                f"Invalid channel: '{channel}'. Supported channels: "
                f"{sorted(SUPPORTED_CHANNELS)}",
                details={"channel": channel},
            )
        return normalized

    @staticmethod
    def _resolve_message(context: ServiceContext) -> str:
        message = context.get_metadata(MetadataKeys.MESSAGE)
        if not isinstance(message, str) or not message.strip():
            raise NotificationServiceError(
                "message must be a non-empty string", details={"message": message}
            )
        return message

    @staticmethod
    def _resolve_optional_str(context: ServiceContext, key: str) -> Optional[str]:
        """Return the text value of ``key``; missing or blank gives None."""
        value = context.get_metadata(key)
        if not isinstance(value, str) or not value.strip():
            return None
        return value.strip()

    @staticmethod
    def _require_credential(context: ServiceContext, key: str, channel: str) -> str:
        value = context.get_metadata(key)
        if not isinstance(value, str) or not value.strip():
            raise NotificationServiceError(
                f"Missing credential '{key}' for channel '{channel}'",
                details={"channel": channel, "credential": key},
            )
        return value.strip()

    @staticmethod
    def _send_discord(
        http_client: Any,
        webhook_url: str,
        message: str,
        title: Optional[str],
        image_path: Optional[str],
    ) -> Tuple[str, Dict[str, Any]]:
        """Post to a webhook: an embed when there is a title, plain content otherwise."""
        payload: Dict[str, Any] = (
            {"embeds": [{"title": title, "description": message}]}
            if title
            else {"content": message}
        )

        try:
            if image_path:
                with open(image_path, "rb") as file_obj:
                    files = {"file": (os.path.basename(image_path), file_obj)}
                    data = {"payload_json": json.dumps(payload)}
                    response = http_client.post(
                        webhook_url, data=data, files=files, timeout=_REQUEST_TIMEOUT_SECONDS
                    )
            else:
                response = http_client.post(
                    webhook_url, json=payload, timeout=_REQUEST_TIMEOUT_SECONDS
                )
        except FileNotFoundError as exc:
            raise NotificationServiceError(
                f"Image file not found: '{image_path}'", details={"image_path": image_path}
            ) from exc
        except NotificationServiceError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize any transport-level error
            # requests quotes the webhook URL, which contains the webhook token.
            raise NotificationServiceError(
                "Discord webhook request failed",
                details={"error": f"{type(exc).__name__}: {redact_secrets(exc)}"},
            ) from None

        status_code = getattr(response, "status_code", None)
        if status_code not in _DISCORD_SUCCESS_STATUS_CODES:
            raise NotificationServiceError(
                f"Discord webhook returned unexpected status code: {status_code}",
                details={"status_code": status_code, "body": getattr(response, "text", "")},
            )
        return "sent", {"status_code": status_code}

    @staticmethod
    def _send_telegram(
        http_client: Any,
        bot_token: str,
        chat_id: str,
        message: str,
        title: Optional[str],
        image_path: Optional[str],
    ) -> Tuple[str, Dict[str, Any]]:
        """Send a message, or a photo with the text as caption when there is an image.

        Telegram has no title, so the title becomes the first line of the text.
        """
        text = f"{title}\n\n{message}" if title else message
        base_url = f"https://api.telegram.org/bot{bot_token}"

        try:
            if image_path:
                with open(image_path, "rb") as file_obj:
                    files = {"photo": (os.path.basename(image_path), file_obj)}
                    data = {"chat_id": chat_id, "caption": text}
                    response = http_client.post(
                        f"{base_url}/sendPhoto",
                        data=data,
                        files=files,
                        timeout=_REQUEST_TIMEOUT_SECONDS,
                    )
            else:
                data = {"chat_id": chat_id, "text": text}
                response = http_client.post(
                    f"{base_url}/sendMessage", data=data, timeout=_REQUEST_TIMEOUT_SECONDS
                )
        except FileNotFoundError as exc:
            raise NotificationServiceError(
                f"Image file not found: '{image_path}'", details={"image_path": image_path}
            ) from exc
        except NotificationServiceError:
            raise
        except Exception as exc:
            # requests quotes the URL, which contains the bot token.
            raise NotificationServiceError(
                "Telegram API request failed",
                details={"error": f"{type(exc).__name__}: {redact_secrets(exc)}"},
            ) from None

        body: Optional[Dict[str, Any]]
        try:
            body = response.json()
        except Exception:  
            body = None

        status_code = getattr(response, "status_code", None)
        is_ok = bool(body.get("ok")) if isinstance(body, dict) else False
        if status_code != 200 or not is_ok:
            description = body.get("description") if isinstance(body, dict) else None
            raise NotificationServiceError(
                f"Telegram API call failed: {description or status_code}",
                details={"status_code": status_code, "body": body},
            )
        return "sent", body or {}

    def health_check(self) -> bool:
        """Return whether an HTTP client is available. Makes no network call and never raises."""
        try:
            self._get_http_client()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"NotificationService.health_check failed: {exc}")
            return False