"""TelegramAllowlistPolicy: which Telegram chats may give commands.

An empty list means that nobody may, never that everybody may.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Optional

AUTHORIZED: str = "AUTHORIZED"
REJECTED_UNAUTHORIZED: str = "REJECTED_UNAUTHORIZED"


@dataclass(frozen=True)
class AllowlistDecision:
    """The verdict, with a reason for the audit log."""

    action: str
    authorized: bool
    reason: str


@dataclass(frozen=True)
class TelegramAllowlistPolicy:
    """Allows only the chats in ``allowed_chat_ids``."""

    allowed_chat_ids: FrozenSet[str]

    def evaluate(self, chat_id: Optional[str]) -> AllowlistDecision:
        """Check one chat. ``None`` is refused."""
        if not self.allowed_chat_ids:
            return AllowlistDecision(
                action=REJECTED_UNAUTHORIZED,
                authorized=False,
                reason="no allowed chat ids configured (fail closed)",
            )

        if chat_id is None:
            return AllowlistDecision(
                action=REJECTED_UNAUTHORIZED,
                authorized=False,
                reason="no chat id supplied with the inbound command",
            )

        if chat_id not in self.allowed_chat_ids:
            return AllowlistDecision(
                action=REJECTED_UNAUTHORIZED,
                authorized=False,
                reason=f"chat id {chat_id!r} is not in the configured allowlist",
            )

        return AllowlistDecision(
            action=AUTHORIZED,
            authorized=True,
            reason=f"chat id {chat_id!r} is in the configured allowlist",
        )


_TELEGRAM_ALLOWED_CHAT_IDS_ENV: str = "TELEGRAM_ALLOWED_CHAT_IDS"
_TELEGRAM_CHAT_ID_ENV: str = "TELEGRAM_CHAT_ID"


def _parse_chat_id_list(raw: Optional[str]) -> FrozenSet[str]:
    """Split ``111,222`` into a set. Blank parts are dropped."""
    if not raw:
        return frozenset()
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def load_telegram_allowlist_policy(env_get=None) -> TelegramAllowlistPolicy:
    """Read the allowed chats from the environment.

    ``TELEGRAM_ALLOWED_CHAT_IDS`` (comma-separated) decides. Without it only
    ``TELEGRAM_CHAT_ID``, the chat that receives the notifications, is allowed. Without both
    nobody is.

    Args:
        env_get: replaces ``config.get_str`` in tests.
    """
    if env_get is None:
        from Core.config import config as _config

        env_get = _config.get_str

    allowed_chat_ids = _parse_chat_id_list(env_get(_TELEGRAM_ALLOWED_CHAT_IDS_ENV, None))
    if not allowed_chat_ids:
        allowed_chat_ids = _parse_chat_id_list(env_get(_TELEGRAM_CHAT_ID_ENV, None))

    return TelegramAllowlistPolicy(allowed_chat_ids=allowed_chat_ids)