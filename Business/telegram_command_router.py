"""Reads a Telegram message as a command. It only parses: it runs nothing and does not check who
sent the message.

    /scan  /journal  /review  /health  /help    no argument
    /plan SYMBOL                                exactly one argument
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple

#: UNKNOWN: no such command. INVALID: an empty message, or a known command with wrong arguments.
PARSED: str = "PARSED"
UNKNOWN_COMMAND: str = "UNKNOWN_COMMAND"
INVALID_COMMAND: str = "INVALID_COMMAND"

#: Lower case, with the slash and without ``@BotName``.
SUPPORTED_COMMANDS: FrozenSet[str] = frozenset(
    {"/scan", "/plan", "/journal", "/review", "/health", "/help"}
)

_ZERO_ARG_COMMANDS: FrozenSet[str] = frozenset(
    {"/scan", "/journal", "/review", "/health", "/help"}
)


@dataclass(frozen=True)
class ParsedCommand:
    """The result of parsing, also for a message that is not a valid command, so that every message
    can be written to the audit log.

    ``args`` and ``raw_text`` are kept as received. ``symbol`` is in upper case and only set for
    a valid ``/plan``. ``reason`` is ``None`` when the command is valid.
    """

    action: str
    is_valid: bool
    command: str
    args: Tuple[str, ...]
    symbol: Optional[str]
    raw_text: str
    reason: Optional[str]


def _strip_bot_suffix(command_word: str) -> str:
    """Drop ``@BotName``, which Telegram adds to commands in group chats."""
    at_index = command_word.find("@")
    return command_word[:at_index] if at_index != -1 else command_word


def parse_command(raw_text: str) -> ParsedCommand:
    """Parse one message. Never raises: ``None`` and blank text give ``INVALID_COMMAND``."""
    original = raw_text if raw_text is not None else ""
    text = original.strip()

    if not text:
        return ParsedCommand(
            action=INVALID_COMMAND,
            is_valid=False,
            command="",
            args=(),
            symbol=None,
            raw_text=original,
            reason="empty command text",
        )

    tokens = text.split()
    command = _strip_bot_suffix(tokens[0]).lower()
    args: Tuple[str, ...] = tuple(tokens[1:])

    if command not in SUPPORTED_COMMANDS:
        return ParsedCommand(
            action=UNKNOWN_COMMAND,
            is_valid=False,
            command=command,
            args=args,
            symbol=None,
            raw_text=original,
            reason=f"{command!r} is not a supported command",
        )

    if command == "/plan":
        if len(args) != 1 or not args[0].strip():
            return ParsedCommand(
                action=INVALID_COMMAND,
                is_valid=False,
                command=command,
                args=args,
                symbol=None,
                raw_text=original,
                reason="/plan requires exactly one SYMBOL argument",
            )
        return ParsedCommand(
            action=PARSED,
            is_valid=True,
            command=command,
            args=args,
            symbol=args[0].strip().upper(),
            raw_text=original,
            reason=None,
        )

    if command in _ZERO_ARG_COMMANDS and args:
        return ParsedCommand(
            action=INVALID_COMMAND,
            is_valid=False,
            command=command,
            args=args,
            symbol=None,
            raw_text=original,
            reason=f"{command!r} does not take any arguments",
        )

    return ParsedCommand(
        action=PARSED,
        is_valid=True,
        command=command,
        args=args,
        symbol=None,
        raw_text=original,
        reason=None,
    )