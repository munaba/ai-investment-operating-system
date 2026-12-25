"""Strip credentials out of error text before it is stored, logged or exported.

Network errors from ``requests``/``urllib3`` quote the full request URL, and
Telegram's Bot API puts the bot token in the URL path
(``https://api.telegram.org/bot<TOKEN>/sendMessage``). Such text reaches
``scheduler_job_runs.detail``, audit payloads and the public dashboard
snapshot, so every error string from a credentialed call goes through
:func:`redact_secrets` first.
"""
from __future__ import annotations

import re

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Telegram bot token, with or without the "bot" URL prefix.
    (re.compile(r"(bot)?\d{6,12}:[A-Za-z0-9_-]{30,}"), r"\1<redacted-telegram-token>"),
    # Discord webhook id/token.
    (re.compile(r"(discord(?:app)?\.com/api/webhooks/)\d+/[A-Za-z0-9_-]+"), r"\1<redacted>"),
    # Google API keys (Gemini).
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), "<redacted-google-key>"),
    # sk-... keys (OpenAI style, also used by the local 9router gateway).
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "<redacted-key>"),
    (re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE), r"\1<redacted>"),
    # key=/token=/API_KEY= with a bare or quoted value (word boundary, so
    # "monkey=" or a "turnkey=" field in ordinary text is left alone). The
    # quotes and backslashes stay, so redacted JSON is still valid JSON.
    (
        re.compile(
            r"(\b(?:\w*(?:api[_-]?key|token|secret|password)|key)=(?:\\?['\"])?)[^&\s'\"\\]+", re.IGNORECASE
        ),
        r"\1<redacted>",
    ),
    # "api_key": "..." as in JSON or a printed dict.
    (
        re.compile(
            r"(\b\w*(?:api[_-]?key|token|secret|password)\\?['\"]\s*:\s*\\?['\"])[^'\"\\]+", re.IGNORECASE
        ),
        r"\1<redacted>",
    ),
)


def redact_secrets(text: object, limit: int | None = None) -> str:
    """Return ``str(text)`` with known credential formats replaced, then
    cut to ``limit`` characters (redacting first, so a cut can never leave
    half a token unmatched)."""
    result = str(text)
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result if limit is None else result[:limit]
