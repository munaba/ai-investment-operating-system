"""Telegram commands: fetch updates, check the allowlist, run the command, reply and audit.

The saved ``last_update_id`` decides what was already handled. It moves after every update,
so a crash can repeat only the update that was running. ``main.py telegram poll`` does one round.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, List, Optional

from Business.telegram_allowlist_policy import (
    TelegramAllowlistPolicy,
    load_telegram_allowlist_policy,
)
from Business.telegram_command_router import ParsedCommand, parse_command
from Core.exceptions import RepositoryError
from Core.redaction import redact_secrets
from Orchestration.telegram_command_executor import ExecutionResult, TelegramCommandExecutor
from Repository.persistence.telegram_command_audit_repository import (
    ERROR,
    EXECUTED,
    EXECUTED_REPLY_FAILED,
    REJECTED_UNAUTHORIZED,
    TelegramCommandAuditRepository,
)
from Repository.persistence.telegram_inbound_state_repository import (
    DEFAULT_STATE_KEY,
    TelegramInboundStateRepository,
)
from Services.metadata_keys import MetadataKeys
from Services.notification_service import NotificationService
from Services.service_context import ServiceContext

TELEGRAM_BOT_TOKEN_ENV: str = "TELEGRAM_BOT_TOKEN"

_REPLY_AGENT_NAME: str = "telegram_inbound_control_plane"

# For the getUpdates call.
_REQUEST_TIMEOUT_SECONDS: int = 10

# How long Telegram may wait for a new update; 0 answers at once. Keep it below the request
# timeout, or a poll without updates ends as an error.
_DEFAULT_POLL_TIMEOUT_SECONDS: int = 0


class TelegramInboundControlPlaneError(Exception):
    """A failed ``getUpdates`` call. ``poll_once`` turns it into a failed ``PollOutcome``."""


def _default_clock() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class UpdateOutcome:
    """What happened to one update.

    ``status`` is a status of the audit table, or one of the ``SKIPPED_*`` values below.
    ``reply_sent`` is False both when no reply was tried and when it failed.
    """

    update_id: int
    chat_id: Optional[str]
    command: str
    status: str
    reply_sent: bool
    detail: Optional[str] = None


# Not written to the audit table.
SKIPPED_NO_COMMAND: str = "SKIPPED_NO_COMMAND"
SKIPPED_DUPLICATE: str = "SKIPPED_DUPLICATE"


@dataclass
class PollOutcome:
    """The result of one ``poll_once`` call.

    If ``polling_failed`` is True, nothing was handled and ``updates`` is empty. ``last_update_id``
    is None if no update was ever handled, or if the saved value could not be read.
    """

    polling_failed: bool
    polling_error: Optional[str]
    updates: List[UpdateOutcome] = field(default_factory=list)
    last_update_id: Optional[int] = None


class TelegramInboundControlPlane:
    """Handles the commands of one bot. ``state_key`` names its saved offset."""

    def __init__(
        self,
        allowlist_policy: TelegramAllowlistPolicy,
        executor: TelegramCommandExecutor,
        audit_repository: TelegramCommandAuditRepository,
        inbound_state_repository: TelegramInboundStateRepository,
        notification_service: NotificationService,
        *,
        bot_token: str,
        http_client: Optional[Any] = None,
        clock: Callable[[], str] = _default_clock,
        state_key: str = DEFAULT_STATE_KEY,
        poll_timeout_seconds: int = _DEFAULT_POLL_TIMEOUT_SECONDS,
    ) -> None:
        """``http_client`` needs a ``get`` like the one of ``requests``, which is the default.
        ``clock`` returns the current time as ISO 8601 text in UTC."""
        self._allowlist_policy = allowlist_policy
        self._executor = executor
        self._audit_repository = audit_repository
        self._inbound_state_repository = inbound_state_repository
        self._notification_service = notification_service
        self._bot_token = bot_token
        self._http_client = http_client
        self._clock = clock
        self._state_key = state_key
        self._poll_timeout_seconds = poll_timeout_seconds

    def poll_once(self) -> PollOutcome:
        """Fetch one batch of updates and handle them in ``update_id`` order.

        A failure to read the offset, to fetch or to handle an update is part of the result. Only a
        failure to save the new offset raises (``RepositoryError``).
        """
        try:
            last_update_id = self._inbound_state_repository.get_last_update_id(self._state_key)
        except RepositoryError as exc:
            return PollOutcome(
                polling_failed=True,
                polling_error=(
                    f"could not read the durable polling offset: {exc}. Run "
                    "'python main.py init' if the "
                    "telegram_control tables are not yet migrated."
                ),
                updates=[],
                last_update_id=None,
            )

        try:
            raw_updates = self._fetch_updates(last_update_id)
        except TelegramInboundControlPlaneError as exc:
            return PollOutcome(
                polling_failed=True,
                polling_error=redact_secrets(exc),
                updates=[],
                last_update_id=last_update_id,
            )

        outcomes: List[UpdateOutcome] = []
        high_water_mark = last_update_id

        for raw_update in sorted(raw_updates, key=lambda item: item.get("update_id", 0)):
            update_id = raw_update.get("update_id")
            if update_id is None:
                # Telegram always sends update_id. Without one there is nothing to save, so skip it.
                continue

            if high_water_mark is not None and update_id <= high_water_mark:
                outcomes.append(
                    UpdateOutcome(
                        update_id=update_id,
                        chat_id=self._extract_chat_id(raw_update),
                        command="",
                        status=SKIPPED_DUPLICATE,
                        reply_sent=False,
                        detail="update_id at or below the durable offset; skipped",
                    )
                )
                continue

            outcome = self._process_update(raw_update)
            outcomes.append(outcome)

            # Save after every update, also after an ERROR, so one bad update cannot block the rest.
            high_water_mark = update_id
            self._inbound_state_repository.set_last_update_id(
                update_id, updated_at=self._clock(), state_key=self._state_key
            )

        return PollOutcome(
            polling_failed=False,
            polling_error=None,
            updates=outcomes,
            last_update_id=high_water_mark,
        )

    # --- Handling one update ---

    def _process_update(self, raw_update: dict) -> UpdateOutcome:
        """Handle one new update. Never raises: an unexpected error is audited as ``ERROR``."""
        update_id = raw_update["update_id"]
        chat_id = self._extract_chat_id(raw_update)
        text = self._extract_text(raw_update)

        if text is None:
            # A photo, sticker or service message: nothing to run or audit.
            return UpdateOutcome(
                update_id=update_id,
                chat_id=chat_id,
                command="",
                status=SKIPPED_NO_COMMAND,
                reply_sent=False,
                detail="update carried no message text",
            )

        try:
            parsed = parse_command(text)
            decision = self._allowlist_policy.evaluate(chat_id)

            if not decision.authorized:
                self._audit_repository.record(
                    parsed.command,
                    status=REJECTED_UNAUTHORIZED,
                    received_at=self._clock(),
                    update_id=update_id,
                    chat_id=chat_id,
                    raw_text=text,
                    detail=decision.reason,
                )
                # No reply, so a stranger cannot find out that the bot is active.
                return UpdateOutcome(
                    update_id=update_id,
                    chat_id=chat_id,
                    command=parsed.command,
                    status=REJECTED_UNAUTHORIZED,
                    reply_sent=False,
                    detail=decision.reason,
                )

            return self._execute_and_reply(parsed, chat_id=chat_id, update_id=update_id, text=text)
        except Exception as exc:  # noqa: BLE001 -- one bad update must not block the next ones
            detail = redact_secrets(exc)
            try:
                self._audit_repository.record(
                    "",
                    status=ERROR,
                    received_at=self._clock(),
                    update_id=update_id,
                    chat_id=chat_id,
                    raw_text=text,
                    detail=detail,
                )
            except Exception:  # noqa: BLE001 -- the audit table is down; still finish this update
                pass
            return UpdateOutcome(
                update_id=update_id,
                chat_id=chat_id,
                command="",
                status=ERROR,
                reply_sent=False,
                detail=detail,
            )

    def _execute_and_reply(
        self, parsed: ParsedCommand, *, chat_id: Optional[str], update_id: int, text: str
    ) -> UpdateOutcome:
        """Run an allowed command, send the reply and write one audit row."""
        result: ExecutionResult = self._executor.execute(parsed, chat_id=chat_id, update_id=update_id)

        reply_sent = False
        reply_detail: Optional[str] = None
        if chat_id is not None:
            reply_sent, reply_detail = self._send_reply(chat_id, result.reply_text)
        else:
            reply_detail = "no chat id available to reply to"

        final_status = result.outcome
        final_detail = result.detail
        if result.outcome == EXECUTED and not reply_sent:
            # Only EXECUTED has its own status for a failed reply. Otherwise the status stays and
            # the reply failure is added to the detail.
            final_status = EXECUTED_REPLY_FAILED
            final_detail = reply_detail if final_detail is None else f"{final_detail}; {reply_detail}"
        elif not reply_sent and reply_detail is not None:
            final_detail = reply_detail if final_detail is None else f"{final_detail}; {reply_detail}"

        self._audit_repository.record(
            parsed.command,
            status=final_status,
            received_at=self._clock(),
            update_id=update_id,
            chat_id=chat_id,
            raw_text=text,
            detail=final_detail,
        )

        return UpdateOutcome(
            update_id=update_id,
            chat_id=chat_id,
            command=parsed.command,
            status=final_status,
            reply_sent=reply_sent,
            detail=final_detail,
        )

    # --- Reply ---

    def _send_reply(self, chat_id: str, text: str) -> "tuple[bool, Optional[str]]":
        """Return ``(True, None)``, or ``(False, reason)`` if the reply was not sent.

        The reply goes to the chat that asked, while ``TelegramNotificationChannel`` always uses the
        configured chat. That is why this calls the service directly.
        """
        context = ServiceContext(
            agent_name=_REPLY_AGENT_NAME,
            provider_name="",
            request_id=str(uuid.uuid4()),
            user_input="",
            metadata={
                MetadataKeys.CHANNEL: "telegram",
                MetadataKeys.MESSAGE: text,
                MetadataKeys.TELEGRAM_BOT_TOKEN: self._bot_token,
                MetadataKeys.TELEGRAM_CHAT_ID: chat_id,
            },
        )
        try:
            result = self._notification_service.execute(context)
        except Exception as exc:  # noqa: BLE001 -- the command ran, so it must still be audited
            return False, redact_secrets(exc)

        if result.success:
            return True, None
        return False, result.message or "reply send failed"

    # --- Fetching updates ---

    def _fetch_updates(self, last_update_id: Optional[int]) -> List[dict]:
        """Return the raw updates after ``last_update_id``.

        Raises ``TelegramInboundControlPlaneError`` if the call fails or the answer is not ``ok``.
        """
        http_client = self._get_http_client()
        base_url = f"https://api.telegram.org/bot{self._bot_token}"
        params = {"timeout": self._poll_timeout_seconds}
        if last_update_id is not None:
            params["offset"] = last_update_id + 1

        try:
            response = http_client.get(
                f"{base_url}/getUpdates", params=params, timeout=_REQUEST_TIMEOUT_SECONDS
            )
        except Exception as exc:  # noqa: BLE001 -- normalize any transport-level error
            # The request URL in exc contains the bot token.
            raise TelegramInboundControlPlaneError(f"getUpdates request failed: {redact_secrets(exc)}") from None

        try:
            body = response.json()
        except Exception as exc:  # noqa: BLE001
            raise TelegramInboundControlPlaneError(
                f"getUpdates returned a non-JSON body: {exc}"
            ) from exc

        status_code = getattr(response, "status_code", None)
        is_ok = bool(body.get("ok")) if isinstance(body, dict) else False
        if status_code != 200 or not is_ok:
            description = body.get("description") if isinstance(body, dict) else None
            raise TelegramInboundControlPlaneError(
                f"getUpdates call failed: {description or status_code}"
            )

        result = body.get("result") if isinstance(body, dict) else None
        return list(result) if isinstance(result, list) else []

    def _get_http_client(self) -> Any:
        if self._http_client is not None:
            return self._http_client
        try:
            import requests
        except ImportError as exc:
            raise TelegramInboundControlPlaneError(
                "requests is not installed. Install it with 'pip install requests'."
            ) from exc
        return requests

    # --- Reading a raw update ---

    @staticmethod
    def _extract_chat_id(raw_update: dict) -> Optional[str]:
        """Return the chat id, or None for an edited message, a channel post and the like."""
        message = raw_update.get("message")
        if not isinstance(message, dict):
            return None
        chat = message.get("chat")
        if not isinstance(chat, dict):
            return None
        chat_id = chat.get("id")
        return str(chat_id) if chat_id is not None else None

    @staticmethod
    def _extract_text(raw_update: dict) -> Optional[str]:
        """Return the message text, or None if there is none (a photo, a sticker)."""
        message = raw_update.get("message")
        if not isinstance(message, dict):
            return None
        text = message.get("text")
        return text if isinstance(text, str) and text != "" else None


def build_control_plane_from_graph(
    graph: Any,
    *,
    allowlist_policy: Optional[TelegramAllowlistPolicy] = None,
    http_client: Optional[Any] = None,
    clock: Callable[[], str] = _default_clock,
    state_key: str = DEFAULT_STATE_KEY,
    poll_timeout_seconds: int = _DEFAULT_POLL_TIMEOUT_SECONDS,
    env_get: Optional[Callable[[str, Optional[str]], Optional[str]]] = None,
) -> TelegramInboundControlPlane:
    """Build a control plane from an ``ApplicationGraph``.

    Nothing calls this: ``Core.composition_root`` builds the control plane itself. Raises
    ``ValueError`` if ``TELEGRAM_BOT_TOKEN`` is not set.
    """
    if env_get is None:
        from Core.config import config as _config

        env_get = _config.get_str

    bot_token = env_get(TELEGRAM_BOT_TOKEN_ENV, None)
    if not bot_token:
        raise ValueError(
            f"{TELEGRAM_BOT_TOKEN_ENV} is not configured; cannot build a "
            "TelegramInboundControlPlane without it."
        )

    resolved_allowlist_policy = allowlist_policy or load_telegram_allowlist_policy(env_get=env_get)

    audit_repository = TelegramCommandAuditRepository(graph.database_manager)
    inbound_state_repository = TelegramInboundStateRepository(graph.database_manager)

    executor = TelegramCommandExecutor(
        graph.manual_scan_service,
        graph.decision_brief_service,
        graph.journal_service,
        graph.performance_summary_production_service,
    )

    notification_service = graph.service_registry.get("notification_service")

    return TelegramInboundControlPlane(
        resolved_allowlist_policy,
        executor,
        audit_repository,
        inbound_state_repository,
        notification_service,
        bot_token=bot_token,
        http_client=http_client,
        clock=clock,
        state_key=state_key,
        poll_timeout_seconds=poll_timeout_seconds,
    )