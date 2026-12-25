"""TelegramCommandExecutor: runs one parsed Telegram command and returns the reply text.

No command can place an order. The caller checks beforehand that the chat is allowed, and
afterwards sends the reply and writes the audit row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, List, Optional, Protocol

from Business.performance_summary_service import PerformanceSummary
from Business.report_service import Report
from Business.telegram_command_router import INVALID_COMMAND as PARSE_INVALID_COMMAND
from Business.telegram_command_router import PARSED as PARSE_PARSED
from Business.telegram_command_router import ParsedCommand
from Business.telegram_command_router import UNKNOWN_COMMAND as PARSE_UNKNOWN_COMMAND
from Core.bootstrap import DEFAULT_PAPER_ACCOUNT_ID
from Core.redaction import redact_secrets
from Database.models import DecisionBrief, JournalEntry
from Repository.persistence.telegram_command_audit_repository import (
    ERROR,
    EXECUTED,
    UNKNOWN_COMMAND,
)

HELP_TEXT: str = (
    "Available commands:\n"
    "/scan - run the manual watchlist scan and list recommendations\n"
    "/plan SYMBOL - show (or generate) the latest decision brief for SYMBOL\n"
    "/journal - list your recorded journal entries\n"
    "/review - show the current performance summary\n"
    "/health - run the system diagnostic check\n"
    "/help - show this message"
)

# Keeps the /journal reply short.
_JOURNAL_REPLY_LIMIT: int = 10


class _ManualScanServiceProtocol(Protocol):
    def run_scan(self, generated_at: str) -> Report: ...


class _DecisionBriefServiceProtocol(Protocol):
    def generate_brief(self, symbol: str, *, risk_inputs=None) -> DecisionBrief: ...

    def get_latest_brief(self, symbol: str) -> Optional[DecisionBrief]: ...


class _JournalServiceProtocol(Protocol):
    def list_all(self) -> List[JournalEntry]: ...


class _PerformanceSummaryProductionServiceProtocol(Protocol):
    def get_performance_summary(
        self,
        account_id: str,
        *,
        start_timestamp: Optional[str] = None,
        end_timestamp: Optional[str] = None,
    ) -> PerformanceSummary: ...


def _default_clock() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ExecutionResult:
    """The reply to one command and what the audit row needs.

    ``outcome`` is ``EXECUTED``, ``UNKNOWN_COMMAND`` or ``ERROR``. ``detail`` is the reason if it
    is not ``EXECUTED``. ``chat_id``, ``update_id`` and ``raw_text`` are passed through unchanged.
    """

    command: str
    success: bool
    reply_text: str
    outcome: str
    chat_id: Optional[str]
    update_id: Optional[int]
    raw_text: str
    detail: Optional[str] = None


class TelegramCommandExecutor:
    """Maps each command to a service of the application graph."""

    def __init__(
        self,
        manual_scan_service: _ManualScanServiceProtocol,
        decision_brief_service: _DecisionBriefServiceProtocol,
        journal_service: _JournalServiceProtocol,
        performance_summary_production_service: _PerformanceSummaryProductionServiceProtocol,
        *,
        account_id: str = DEFAULT_PAPER_ACCOUNT_ID,
        clock: Callable[[], str] = _default_clock,
    ) -> None:
        """``/review`` reports on ``account_id``, which never comes from the chat.
        ``clock`` returns the time of a scan as ISO 8601 text in UTC."""
        self._manual_scan_service = manual_scan_service
        self._decision_brief_service = decision_brief_service
        self._journal_service = journal_service
        self._performance_summary_production_service = performance_summary_production_service
        self._account_id = account_id
        self._clock = clock

    def execute(
        self,
        parsed: ParsedCommand,
        *,
        chat_id: Optional[str] = None,
        update_id: Optional[int] = None,
    ) -> ExecutionResult:
        """Run ``parsed``. Never raises: a service error gives an ``ERROR`` result."""
        if parsed.action != PARSE_PARSED:
            # The audit has no status for wrong arguments, so both cases use UNKNOWN_COMMAND.
            assert parsed.action in (PARSE_UNKNOWN_COMMAND, PARSE_INVALID_COMMAND)
            return ExecutionResult(
                command=parsed.command,
                success=False,
                reply_text=parsed.reason or "Unrecognized or malformed command.",
                outcome=UNKNOWN_COMMAND,
                chat_id=chat_id,
                update_id=update_id,
                raw_text=parsed.raw_text,
                detail=parsed.reason,
            )

        try:
            reply_text = self._dispatch(parsed)
        except Exception as exc:  # noqa: BLE001 -- the chat must always get an answer
            return ExecutionResult(
                command=parsed.command,
                success=False,
                reply_text=(
                    f"Something went wrong running {parsed.command}. "
                    "Please try again later."
                ),
                outcome=ERROR,
                chat_id=chat_id,
                update_id=update_id,
                raw_text=parsed.raw_text,
                detail=redact_secrets(exc),
            )

        return ExecutionResult(
            command=parsed.command,
            success=True,
            reply_text=reply_text,
            outcome=EXECUTED,
            chat_id=chat_id,
            update_id=update_id,
            raw_text=parsed.raw_text,
            detail=None,
        )

    def _dispatch(self, parsed: ParsedCommand) -> str:
        if parsed.command == "/scan":
            return self._handle_scan()
        if parsed.command == "/plan":
            assert parsed.symbol is not None  # PARSED /plan always has a symbol
            return self._handle_plan(parsed.symbol)
        if parsed.command == "/journal":
            return self._handle_journal()
        if parsed.command == "/review":
            return self._handle_review()
        if parsed.command == "/health":
            return self._handle_health()
        if parsed.command == "/help":
            return HELP_TEXT
        # Unreachable: a PARSED command is always one of the six above.
        raise AssertionError(f"unhandled supported command: {parsed.command!r}")

    def _handle_scan(self) -> str:
        report = self._manual_scan_service.run_scan(generated_at=self._clock())
        if not report.recommendations:
            return f"Scan complete ({report.generated_at}): no recommendations."
        lines = [f"Scan complete ({report.generated_at}), {report.total_symbols} symbol(s):"]
        for rec in report.recommendations:
            lines.append(
                f"  #{rec.rank} {rec.symbol}: {rec.recommendation} "
                f"(confidence={rec.confidence}, priority={rec.priority})"
            )
        return "\n".join(lines)

    def _handle_plan(self, symbol: str) -> str:
        """Show the newest saved brief, or create one if there is none.

        Telegram supplies no risk inputs, so a brief created here never contains a price plan.
        """
        brief = self._decision_brief_service.get_latest_brief(symbol)
        if brief is None:
            brief = self._decision_brief_service.generate_brief(symbol, risk_inputs=None)
        lines = [f"Plan for {brief.symbol} ({brief.generated_at}): {brief.status}"]
        if brief.status == "SUCCESS":
            lines.append(
                f"  entry={brief.entry_price} stop={brief.stop_loss_price} "
                f"target={brief.take_profit_price} size={brief.position_size} "
                f"r:r={brief.risk_reward_ratio}"
            )
        elif brief.reason:
            lines.append(f"  {brief.reason}")
        return "\n".join(lines)

    def _handle_journal(self) -> str:
        entries = self._journal_service.list_all()
        if not entries:
            return "Journal is empty."
        recent = list(reversed(entries[-_JOURNAL_REPLY_LIMIT:]))
        lines = [f"Journal ({len(entries)} total, showing {len(recent)} most recent):"]
        for entry in recent:
            outcome = f", outcome={entry.outcome_status}" if entry.outcome_status else ""
            lines.append(
                f"  #{entry.entry_id} {entry.symbol} {entry.decision} "
                f"({entry.decided_at}){outcome}"
            )
        return "\n".join(lines)

    def _handle_review(self) -> str:
        summary = self._performance_summary_production_service.get_performance_summary(
            self._account_id
        )
        return (
            f"Performance summary for account {self._account_id}:\n"
            f"  trades={summary.trade_statistics.total_trades} "
            f"win_rate={summary.win_rate:.2%} "
            f"expectancy={summary.expectancy.expectancy:.4f} "
            f"profit_factor={summary.profit_factor.profit_factor} "
            f"max_drawdown={summary.maximum_drawdown.maximum_drawdown}"
        )

    def _handle_health(self) -> str:
        from Core.doctor import format_report, run_doctor

        report = run_doctor()
        return format_report(report)