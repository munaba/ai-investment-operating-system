"""Command line entry point: ``python main.py COMMAND ...``.

``_COMMANDS`` and ``_STANDALONE_COMMANDS`` at the end list every command. A
handler returns the exit code; wrong arguments raise ``_UsageError``.
"""

from __future__ import annotations

import functools
import math
import re
import shutil
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from Business.execution_policy_config import load_execution_policy
from Business.notification_event import NotificationEvent
from Business.report_service import Report
from Core.bootstrap import DEFAULT_PAPER_ACCOUNT_ID
from Core.composition_root import build_application
from Core.config import config
from Core.doctor import run_doctor_command
from Core.exceptions import RepositoryError, ValidationError
from Core.init_command import run_init
from Core.logger import get_logger
from Database.backup import create_backup, prune_backups, verify_backup
from Database.database_config import DatabaseConfig
from Database.models import RankingSnapshot
from Orchestration.tool_context import ToolContext
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository

logger = get_logger(__name__)

Handler = Callable[[Any, list[str]], int]


# ---------------------------------------------------------------- arguments


class _UsageError(Exception):
    """What is wrong with the typed arguments. Printed; exit code 1."""


def _prints_usage_errors(handler: Handler) -> Handler:
    @functools.wraps(handler)
    def run(app, argv: list[str]) -> int:
        try:
            return handler(app, argv)
        except _UsageError as exc:
            print(exc)
            return 1

    return run


def _group(name: str, usage: str, handlers: dict[str, Handler]) -> Handler:
    """A command that only picks a subcommand: ``watchlist add ...``."""

    @_prints_usage_errors
    def run(app, argv: list[str]) -> int:
        if not argv:
            raise _UsageError(f"Usage: python main.py {usage}")
        if argv[0] not in handlers:
            expected = ", ".join(map(repr, handlers))
            raise _UsageError(f"Unknown {name} subcommand: {argv[0]!r} (expected one of {expected})")
        return handlers[argv[0]](app, argv[1:])

    return run


def _strict_options(argv: list[str], *allowed: str) -> Optional[dict[str, str]]:
    """``--flag value`` pairs as a dict, or ``None`` if anything else was typed.

    A flag that is silently skipped does the opposite of what the user asked:
    ``scheduler idx-tick --dry-run`` used to run a real tick.
    """
    options = dict(zip(argv[::2], argv[1::2]))
    return None if len(argv) % 2 or set(options) - set(allowed) else options


def _options(argv: list[str], usage: str, *allowed: str, required: tuple[str, ...] = ()) -> dict[str, str]:
    """Like ``_strict_options``, but raises ``_UsageError`` for wrong or missing flags."""
    options = _strict_options(argv, *allowed, *required)
    if options is None:
        raise _UsageError(f"Unknown argument(s): {argv!r}. Usage: python main.py {usage}")
    missing = [flag for flag in required if flag not in options]
    if missing:
        raise _UsageError(f"Missing required flag(s): {', '.join(missing)}.\nUsage: python main.py {usage}")
    return options


def _integer(raw: Optional[str], name: str) -> Optional[int]:
    try:
        return None if raw is None else int(raw)
    except ValueError:
        raise _UsageError(f"Invalid {name} value: {raw!r} (must be a whole number)") from None


def _number(raw: Optional[str], name: str) -> Optional[float]:
    """NaN and infinity are refused: every later comparison with them is wrong."""
    try:
        value = None if raw is None else float(raw)
    except ValueError:
        value = math.nan
    if value is not None and not math.isfinite(value):
        raise _UsageError(f"Invalid {name} value: {raw!r} (must be a number)")
    return value


def _first(argv: list[str], usage: str) -> str:
    if not argv:
        raise _UsageError(f"Usage: python main.py {usage}")
    return argv[0]


# ------------------------------------------------------------------- output


def _print_rows(rows: dict[str, Any], width: int, indent: str = "") -> None:
    """One ``label : value`` line per entry, with the colons in one column."""
    for label, value in rows.items():
        print(f"{indent}{label:<{width}}: {value}")


def _attributes(source: Any, names: str) -> dict[str, Any]:
    return {name: getattr(source, name) for name in names.split()}


def _given(rows: dict[str, Any]) -> dict[str, Any]:
    """Without the entries that have no value."""
    return {label: value for label, value in rows.items() if value not in (None, "")}


def _print_episodes(groups: dict[str, Any], if_empty: str) -> None:
    """Results of closed positions per strategy or market regime."""
    if not groups:
        print(f"  {if_empty}")
    for name, statistics in groups.items():
        print(
            f"  {name}: closed_episodes={statistics.closed_episodes}  "
            f"winning={statistics.winning_episodes}  losing={statistics.losing_episodes}  "
            f"breakeven={statistics.breakeven_episodes}  net_profit={statistics.net_profit}  "
            f"average_win={statistics.average_win}  average_loss={statistics.average_loss}"
        )


# ---------------------------------------------------- scan, watchlist, ranking


def _print_manual_scan_report(report: Report) -> None:
    if report.total_symbols == 0:
        print("No symbols found.")
        return
    found = [rec.recommendation for rec in report.recommendations]
    print("Manual Scan Completed\n")
    print(f"Total Symbols : {report.total_symbols}\n")
    _print_rows({label: found.count(label) for label in ("BUY", "WAIT", "SELL")}, 5)
    print()
    for rec in report.recommendations:
        print(f"{rec.symbol}\n{rec.recommendation}\n{rec.confidence}\n")


def _print_scan_snapshot_rows(app, generated_at: str) -> None:
    """The stored rows of one scan. Unlike the report above they include the
    symbols that failed, with the reason."""
    rows = app.snapshot_repository.list_by_scan_time(generated_at)
    if not rows:
        return
    print(f"Scan snapshot -- generated_at: {generated_at}\n")
    for row in rows:
        if row.status != "error":
            print(
                f"{row.symbol:<8} rank={row.rank:<3} score={row.score:<4} "
                f"{row.recommendation:<4} confidence={row.confidence:<6} "
                f"evidence={row.evidence_summary!r}"
            )
        elif row.error_message in ("DATA_ERROR", "ANALYSIS_FAILED", "INSUFFICIENT_DATA", "SKIPPED"):
            print(f"{row.symbol:<8} {row.error_message}")
        else:
            print(f"{row.symbol:<8} DATA_ERROR   reason={row.error_message}")
    print()


def _run_scan_command(app, argv: list[str]) -> int:
    """``scan``: rank the watchlist with the retired v1 rules. ``paper buy``
    needs such a scan result as evidence."""
    if argv:
        print(f"Unknown scan argument(s): {argv!r}. Usage: python main.py scan")
        return 1
    generated_at = datetime.now(timezone.utc).isoformat()
    _print_manual_scan_report(app.manual_scan_service.run_scan(generated_at))
    _print_scan_snapshot_rows(app, generated_at)
    return 0


def _run_watchlist_add(app, argv: list[str]) -> int:
    _first(argv, "watchlist add TICKER [TICKER ...]")
    tickers = [t.upper() for t in argv]
    invalid = [t for t in tickers if not re.fullmatch(r"[A-Z0-9][A-Z0-9./=-]{0,11}", t)]
    if invalid:
        print(f"Not a ticker, nothing added: {', '.join(invalid)}")
        return 1
    for ticker in tickers:
        app.watchlist_repository.add(ticker)
    print(f"Added to watchlist: {', '.join(tickers)}")
    return 0


def _run_watchlist_remove(app, argv: list[str]) -> int:
    _first(argv, "watchlist remove TICKER [TICKER ...]")
    tickers = [t.upper() for t in argv]
    present = set(app.watchlist_repository.list_all())
    removed = [t for t in tickers if t in present]
    missing = [t for t in tickers if t not in present]
    for ticker in removed:
        app.watchlist_repository.remove(ticker)
    if removed:
        print(f"Removed from watchlist: {', '.join(removed)}")
    if missing:
        print(f"Not on the watchlist: {', '.join(missing)}")
    return 1 if missing else 0


def _run_watchlist_list(app, argv: list[str]) -> int:
    tickers = app.watchlist_repository.list_all()
    print(f"Watchlist ({len(tickers)}):" if tickers else "Watchlist is empty.")
    for ticker in tickers:
        print(f"  {ticker}")
    return 0


_run_watchlist_command = _group(
    "watchlist",
    "watchlist <add|remove|list> [TICKER ...]",
    {"add": _run_watchlist_add, "remove": _run_watchlist_remove, "list": _run_watchlist_list},
)


def _run_v2_command(app, argv: list[str]) -> int:
    """``python main.py v2 rank --market idx|us [--as-of YYYY-MM-DD]``.

    Runs the pre-registered v2 ranking (Business/factor_model.py) for one
    market from sessions completed before ``--as-of`` (default: today in
    the market's own time zone), stores it in ``v2_rankings`` and, on a new
    rebalance date, sends the picks as one notification. A failed send exits
    1 and the next run sends it, also when that run has a newer signal date.
    A run without ``--as-of`` is a scheduled one and goes into the job history.
    """
    from zoneinfo import ZoneInfo

    from Business.factor_model import MARKETS

    usage = "Usage: python main.py v2 rank --market idx|us [--as-of YYYY-MM-DD]"
    if not argv or argv[0] != "rank":
        print(usage)
        return 2
    options = _strict_options(argv[1:], "--market", "--as-of")
    if options is None or options.get("--market") not in MARKETS:
        print(usage)
        return 2
    market = MARKETS[options["--market"]]
    now = datetime.now(timezone.utc)
    try:
        as_of = date.fromisoformat(options["--as-of"]) if "--as-of" in options else now.astimezone(
            ZoneInfo(market.timezone)).date()
    except ValueError:
        print(usage)
        return 2

    if "--as-of" in options:
        return 1 if _rank_market(app, market, as_of, now) else 0
    jobs, job = SchedulerStateRepository(app.database_manager), (f"v2_rank_{market.name}", as_of.isoformat())
    jobs.start(*job, started_at=now.isoformat())
    error = _rank_market(app, market, as_of, now)
    finished_at = datetime.now(timezone.utc).isoformat()
    if error:
        jobs.mark_failed(*job, finished_at=finished_at, detail=error)
        return 1
    jobs.mark_success(*job, finished_at=finished_at)
    return 0


def _rank_market(app, market, as_of: date, now: datetime) -> Optional[str]:
    """Rank, store and send. Returns what went wrong, or ``None``."""
    from Business.factor_model import HOLD
    from Business.notification_event import NotificationEventType
    from Business.v2_ranking_service import V2RankingService
    from Repository.persistence.notification_dedup_repository import (
        STATUS_FAILED,
        STATUS_SENT,
        NotificationDedupRepository,
    )
    from Repository.persistence.v2_ranking_repository import V2RankingRepository

    repository = V2RankingRepository(app.database_manager)
    try:
        result = V2RankingService(repository).run(market, as_of, now)
    except Exception as exc:  # noqa: BLE001 -- report cleanly, non-zero exit
        print(f"V2 RANK FAILED market={market.name}: {exc}")
        return str(exc) or type(exc).__name__

    label = market.name.upper()
    print(f"V2 RANK market={market.name} signal_date={result.signal_date} ranked={result.ranked} "
          f"rebalance={result.is_rebalance} already_stored={result.already_stored}")
    if result.is_rebalance:
        print(f"  picks (hold {HOLD} sessions): {', '.join(result.picks)}")
    else:
        print(f"  no rebalance: {result.sessions_since_rebalance} of {HOLD} sessions since the last one")
    print("  top 10: " + ", ".join(f"{s} {v:+.1%}" for s, v in result.top))
    if result.untraded:
        print(f"  not traded for 20 sessions, cannot be bought: {', '.join(result.untraded)}")
    if not repository.outcomes_table_exists():
        print("  finished rebalances are not stored yet: run 'python main.py init' once")

    # Delivery is tracked in notification_dedup_state (signature = signal date
    # of the rebalance), not by "already stored": undelivered picks are sent by
    # the next run, and delivered ones are never sent twice.
    dedup = NotificationDedupRepository(app.database_manager)
    alert_type = f"v2_rank:{market.name}"
    previous = dedup.get(alert_type)
    if previous is None and not result.is_rebalance:
        return None  # sent before delivery was tracked
    rebalance_date = repository.last_rebalance_date(market.name)
    if previous is not None and previous.last_signature == rebalance_date:
        return None

    ranking = repository.get_ranking(market.name, rebalance_date)
    picks = [row.symbol for row in ranking if row.picked]
    v3_extra = [row.symbol for row in ranking[:10] if not row.picked]
    message = (
        f"AIOS v2 picks {label} (closes up to {rebalance_date}, hold {HOLD} trading days):\n"
        + "\n".join(f"{i}. {s}" for i, s in enumerate(picks, 1))
        + (f"\nv3 (top 10) adds: {', '.join(v3_extra)}" if v3_extra else "")
        + (f"\nNot traded for 20 sessions, cannot be bought: {', '.join(result.untraded)}" if result.untraded else "")
        + "\nRule: highest close vs 200-day average. Research signal, not financial advice."
    )
    try:
        app.notification_manager.notify(NotificationEvent(
            event_type=NotificationEventType.NEW_SIGNAL,
            timestamp=now.isoformat(),
            title=f"AIOS v2 picks {label}",
            message=message,
            metadata={"market": market.name, "signal_date": rebalance_date, "picks": picks},
        ))
    except Exception as exc:  # noqa: BLE001 -- picks are stored; the next run retries the send
        print(f"  notification failed: {exc}")
        dedup.record(
            alert_type, last_status=STATUS_FAILED, updated_at=now.isoformat(),
            last_signature=previous.last_signature if previous else None,
            last_sent_at=previous.last_sent_at if previous else None,
        )
        return f"notification failed: {exc}"
    dedup.record(alert_type, last_status=STATUS_SENT, updated_at=now.isoformat(),
                 last_signature=rebalance_date, last_sent_at=now.isoformat())
    print("  notification sent")
    return None


# ------------------------------------------------------------------- backup


def _run_backup_command(argv: list[str]) -> int:
    """``backup [--keep N]``: a verified copy of the live database. ``--keep``
    then deletes older backups; ``BACKUP_MIRROR_DIR`` adds a copy elsewhere."""
    usage = "usage: python main.py backup [--keep N]"
    keep = None
    if argv:
        if len(argv) == 2 and argv[0] == "--keep" and argv[1].isdigit() and int(argv[1]) >= 1:
            keep = int(argv[1])
        else:
            print(f"Unknown backup argument(s): {argv!r} ({usage})")
            return 1

    db_config = DatabaseConfig.from_env()
    try:
        backup_path = create_backup(db_config.db_path)
    except Exception as exc:
        print("BACKUP FAILED: could not create a database backup.")
        print(f"  - {exc}")
        logger.error(
            "Manual database backup failed for db_path=%s -- source database "
            "was not modified.",
            db_config.db_path,
            exc_info=True,
        )
        return 1

    if not verify_backup(backup_path):
        print("BACKUP FAILED: backup file was created but failed verification (not a valid SQLite database).")
        print(f"  - {backup_path}")
        logger.error(
            "Manual database backup for db_path=%s produced an unverifiable file at %s.",
            db_config.db_path,
            backup_path,
        )
        return 1

    print("Backup Created")
    print(f"  source : {db_config.db_path}")
    print(f"  backup : {backup_path}")
    print("  verified: OK (PRAGMA integrity_check passed)")
    if keep is not None:
        # Only after the new backup verified: a failed run never deletes old ones.
        pruned = prune_backups(db_config.db_path, keep)
        print(f"  retention: kept newest {keep}, deleted {len(pruned)}")
    mirror = config.get_str("BACKUP_MIRROR_DIR")
    if mirror:
        # The verified local backup counts as success either way. This is the
        # last line printed, which the tick wrapper sends to Telegram.
        try:
            Path(mirror).mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_path, mirror)
            if keep is not None:
                prune_backups(db_config.db_path, keep, Path(mirror))
            print(f"  mirror : copied to {mirror}")
        except OSError as exc:
            print(f"  mirror : FAILED ({exc}); the local backup is fine")
    return 0


# ------------------------------------------------------------------ reports


def _run_report_daily(app, account_id: str) -> int:
    """``report daily``: run a scan and send the daily report. Running it again
    is the retry: it starts from a fresh scan."""
    generated_at = datetime.now(timezone.utc).isoformat()
    try:
        event = app.daily_report_orchestrator.run_daily_report(account_id, generated_at)
    except Exception as exc:
        print("DAILY REPORT FAILED: could not complete the daily report/notification pipeline.")
        print(f"  - {exc}")
        logger.error(
            "Daily report failed for account_id=%s. The scan it made stays stored.", account_id, exc_info=True
        )
        return 1
    print(f"Daily Report Sent\n\n{event.message}")
    return 0


def _run_report_performance(app, account_id: str) -> int:
    try:
        performance = app.performance_summary_production_service.get_performance_summary(account_id)
    except ValidationError as exc:
        print(f"Cannot build performance summary: {exc.message}")
        return 1
    print("Performance Summary\n")
    print("Trade statistics:")
    _print_rows(_attributes(
        performance.trade_statistics,
        "total_trades buy_trades sell_trades total_volume total_fees total_tax first_trade_time last_trade_time",
    ), 17, "  ")
    print("\nPosition statistics:")
    _print_rows(_attributes(
        performance.position_statistics,
        "winning_positions losing_positions breakeven_positions gross_profit gross_loss net_profit "
        "average_win average_loss",
    ), 19, "  ")
    print()
    _print_rows({
        "Win rate": f"{performance.win_rate:.2%}",
        "Expectancy": performance.expectancy.expectancy,
        "Profit factor": performance.profit_factor.profit_factor,
        "Maximum drawdown": f"{performance.maximum_drawdown.maximum_drawdown:.2%}",
    }, 18)
    return 0


def _run_report_evidence(app, account_id: str) -> int:
    """``report evidence``: how orders were filled, what each trade was based on,
    and results per strategy and per market regime."""
    try:
        attributions = app.trade_attribution_service.get_attribution(account_id)
        strategies = app.strategy_performance_service.get_performance_by_strategy(account_id)
        regimes = app.market_regime_attribution_service.get_performance_by_regime(account_id)
    except ValidationError as exc:
        print(f"Cannot build evidence report: {exc.message}")
        return 1
    execution = app.execution_rate_engine.calculate()
    variety = app.market_regime_attribution_service.get_market_condition_variety()

    print(f"Evidence Report -- account_id={account_id}\n")
    print("Execution rate (order-level, platform-wide, all accounts):")
    _print_rows({
        **_attributes(execution, "resolved_total filled_orders partially_filled_orders non_executed_orders"),
        "execution_rate": f"{execution.execution_rate:.2%}",
    }, 25, "  ")

    print(f"\nTrade attribution ({len(attributions)} trade(s) for {account_id}):")
    if not attributions:
        print("  No trades yet.")
    for trade in attributions:
        held = trade.holding_period_seconds
        print(
            f"  trade_id={trade.trade_id}  symbol={trade.symbol}  action={trade.action}  "
            f"strategy={trade.strategy}  market={trade.market}  risk_category={trade.risk_category}  "
            f"holding_period={'open (not yet closed)' if held is None else f'{held:.0f}s'}"
        )

    print(f"\nPerformance per strategy ({len(strategies)} strategy label(s), closed episodes only):")
    _print_episodes(strategies, "No closed position episodes yet.")
    print(f"\nPerformance per market regime ({len(regimes)} regime label(s), closed episodes only):")
    _print_episodes(regimes, "No closed position episodes yet.")
    print("  Note: 'insufficient_data' means there was not enough price history to classify the opening moment.")

    print("\nMarket conditions of the watchlist now:")
    _print_rows(
        {name: variety[name] for name in (
            "observed_regimes", "regime_count", "symbols_classified", "symbols_insufficient_data")},
        26, "  ",
    )
    for symbol, regime in variety["per_symbol"].items():
        print(f"    {symbol}: {regime}")
    return 0


def _run_report_paper_review(app, account_id: str, since: Optional[str] = None, until: Optional[str] = None) -> int:
    """``report paper-review [account_id] [since] [until]``: journal decisions
    against what was really ordered."""
    try:
        result = app.paper_review_service.review(account_id, since=since, until=until)
    except ValidationError as exc:
        print(f"Cannot build paper review: {exc.message}")
        return 1
    print(f"Paper Review -- account_id={result.account_id}")
    _print_rows({
        "generated_at": result.generated_at,
        "period": f"since={result.period_since!r}  until={result.period_until!r}",
    }, 13, "  ")
    print("\nDecision counts:")
    _print_rows({
        "total_reviewed_decisions": result.total_reviewed_decisions,
        "TAKE": result.take_count, "SKIP": result.skip_count, "WAIT": result.wait_count,
    }, 25, "  ")
    print("\nExecution linkage:")
    _print_rows(_attributes(result, "approved_paper_count linked_order_count linked_trade_count"), 21, "  ")
    for title, breakdown in (
        ("Strategy", result.strategy_breakdown), ("Market-regime", result.market_regime_breakdown),
    ):
        print(f"\n{title} breakdown:")
        if isinstance(breakdown, str):  # NOT_AVAILABLE or INSUFFICIENT_DATA
            print(f"  {breakdown}")
        else:
            _print_episodes(breakdown, "No closed position episodes yet.")
    print("\nAdherence summary:")
    _print_rows(result.adherence_summary, 14, "  ")
    print("\nValuation freshness (PortfolioSnapshot.valuation_status):")
    _print_rows(_attributes(result.valuation_freshness, "status fresh stale unavailable"), 12, "  ")

    print(f"\nDecision traces ({len(result.decision_traces)}):")
    if not result.decision_traces:
        print("  No reviewed decisions in this period.")
    for trace in result.decision_traces:
        outcome, order_id, trade_id = (
            "NOT_AVAILABLE" if value is None else value
            for value in (trace.outcome_status, trace.order_id, trace.trade_id)
        )
        print(
            f"  entry_id={trace.entry_id}  brief_id={trace.brief_id}  symbol={trace.symbol}  "
            f"decision={trace.decision}  decided_at={trace.decided_at}"
        )
        print(
            f"    risk_policy_status={trace.risk_policy_status}  outcome_status={outcome}  "
            f"approved_paper={trace.approved_paper}  order_id={order_id}  trade_id={trade_id}  "
            f"adherence={trace.adherence}"
        )
    return 0


def _run_report_sustained_use(app, account_id: str, window_id: Optional[str] = None) -> int:
    """``report sustained-use [account_id] [window_id]``: evidence of one
    observation window (default: the active one)."""
    try:
        result = app.sustained_use_review_service.generate_review(
            window_id=_integer(window_id, "WINDOW_ID"), account_id=account_id
        )
    except ValidationError as exc:
        print(f"Cannot build sustained-use review report: {exc.message}")
        return 1
    print(app.sustained_use_report_service.build_report(result).text)
    return 0


def _run_report_sustained_use_final(app, window_id: Optional[int]) -> int:
    """``report sustained-use-final [window_id]``: refresh and show the final
    review record. It never changes the human decision."""
    try:
        record = app.sustained_use_final_review_service.refresh_review(
            window_id=window_id, account_id=DEFAULT_PAPER_ACCOUNT_ID
        )
    except ValidationError as exc:
        print(f"Cannot build final review record: {exc.message}")
        return 1
    _print_final_review_record(record)
    return 0


def _with_account(report: Callable[..., int], arguments: int = 1) -> Handler:
    """``report NAME [account_id] ...`` with at most ``arguments`` values."""
    return lambda app, argv: report(app, *(argv[:arguments] or [DEFAULT_PAPER_ACCOUNT_ID]))


_run_report_command = _group(
    "report",
    "report <daily|performance|evidence|paper-review|sustained-use|sustained-use-final> "
    "[account_id] [since|window_id] [until]",
    {
        "daily": lambda app, argv: _run_report_daily(app, DEFAULT_PAPER_ACCOUNT_ID),
        "performance": _with_account(_run_report_performance),
        "evidence": _with_account(_run_report_evidence),
        "paper-review": _with_account(_run_report_paper_review, 3),
        "sustained-use": _with_account(_run_report_sustained_use, 2),
        "sustained-use-final": lambda app, argv: _run_report_sustained_use_final(
            app, _integer(argv[0] if argv else None, "WINDOW_ID")
        ),
    },
)


# ------------------------------------------- final review of a sustained-use window


def _print_final_review_record(record) -> None:
    print(f"Final Review Record #{record.review_id} (window #{record.observation_window_id})\n")
    _print_rows({
        "Reviewed At": record.reviewed_at,
        "Evidence Status": record.evidence_status,
        "Known Limitations": record.known_limitations,
        "Operator Feedback IDs": record.operator_feedback_ids,
        "Human Decision": record.human_decision,
        **_given({
            "Decision Note": record.decision_note,
            "Decided At": record.decided_at,
            "Decided By": record.decided_by,
        }),
        "Created At": record.created_at,
        "Updated At": record.updated_at,
    }, 22)


def _run_sustained_use_final_feedback(app, argv: list[str]) -> int:
    """``--concern`` may be repeated; the other flags may not."""
    texts = {
        "--alert-usefulness": "alert_usefulness",
        "--data-reliability": "data_reliability_feedback",
        "--decision-quality": "decision_quality_feedback",
        "--workflow-usability": "workflow_usability_feedback",
        "--free-text": "free_text",
        "--operator-label": "operator_label",
    }
    options = _options(
        argv,
        "sustained-use-final feedback [--window-id ID] [--rating N] [--alert-usefulness TEXT] "
        "[--data-reliability TEXT] [--decision-quality TEXT] [--workflow-usability TEXT] "
        "[--free-text TEXT] [--concern LABEL ...] [--operator-label TEXT]",
        "--window-id", "--rating", "--concern", *texts,
    )
    try:
        feedback = app.sustained_use_final_review_service.record_feedback(
            window_id=_integer(options.get("--window-id"), "--window-id"),
            operator_rating=_integer(options.get("--rating"), "--rating"),
            concerns=[value for flag, value in zip(argv[::2], argv[1::2]) if flag == "--concern"] or None,
            account_id=DEFAULT_PAPER_ACCOUNT_ID,
            **{name: options.get(flag) for flag, name in texts.items()},
        )
    except ValidationError as exc:
        print(f"Cannot record operator feedback: {exc.message}")
        return 1
    print(f"Operator Feedback #{feedback.feedback_id} (window #{feedback.observation_window_id})\n")
    _print_rows({
        "Recorded At": feedback.recorded_at,
        **_given({
            "Operator Rating": feedback.operator_rating,
            "Alert Usefulness": feedback.alert_usefulness,
            "Data Reliability Feedback": feedback.data_reliability_feedback,
            "Decision Quality Feedback": feedback.decision_quality_feedback,
            "Workflow Usability": feedback.workflow_usability_feedback,
            "Free Text": feedback.free_text,
        }),
        "Concerns": feedback.concerns,
        **_given({"Operator Label": feedback.operator_label}),
    }, 26)
    return 0


def _run_sustained_use_final_decide(app, argv: list[str]) -> int:
    """The only place where a person's decision about a window is stored."""
    options = _options(
        argv,
        "sustained-use-final decide --decision <PENDING|CONTINUE|SIMPLIFY|AUTHORIZE_FUTURE_INVESTIGATION> "
        "[--window-id ID] [--note TEXT] [--decided-by TEXT]",
        "--window-id", "--note", "--decided-by", required=("--decision",),
    )
    try:
        record = app.sustained_use_final_review_service.record_decision(
            human_decision=options["--decision"],
            window_id=_integer(options.get("--window-id"), "--window-id"),
            decision_note=options.get("--note"),
            decided_by=options.get("--decided-by"),
            account_id=DEFAULT_PAPER_ACCOUNT_ID,
        )
    except ValidationError as exc:
        print(f"Cannot record final decision: {exc.message}")
        return 1
    _print_final_review_record(record)
    return 0


_run_sustained_use_final_command = _group(
    "sustained-use-final",
    "sustained-use-final <feedback|decide> ...",
    {"feedback": _run_sustained_use_final_feedback, "decide": _run_sustained_use_final_decide},
)


# ------------------------------------------------------ scheduler and Telegram


def _run_scheduler_idx_tick(app, argv: list[str]) -> int:
    """``--now`` is for tests of one moment; without a time zone it means UTC."""
    raw = _options(argv, "scheduler idx-tick [--now ISO-8601]", "--now").get("--now")
    try:
        now = datetime.now(timezone.utc) if raw is None else datetime.fromisoformat(raw)
    except ValueError:
        print(f"Invalid --now value {raw!r}: expected ISO-8601 (e.g. 2026-08-23T09:15:00+07:00)")
        return 1
    result = app.idx_daily_scheduler.tick(now if now.tzinfo else now.replace(tzinfo=timezone.utc))
    print(
        f"IDX SCHEDULER TICK  now={result.now}  trading_date={result.trading_date}  "
        f"session={result.session}  trading_day={result.trading_day}"
    )
    return 0


def _run_scheduler_status(app, argv: list[str]) -> int:
    raw = _options(argv, "scheduler status [--date YYYY-MM-DD]", "--date").get("--date")
    try:
        date.fromisoformat(raw or "2000-01-01")
    except ValueError:
        print(f"Invalid --date value {raw!r}: expected YYYY-MM-DD")
        return 1
    snapshot = app.health_audit_service.get_snapshot(trading_date=raw)
    print(f"SCHEDULER STATUS  trading_date={snapshot.trading_date}")
    for title, lines in (
        ("jobs", [
            f"{job.job_type}: status={job.status} attempt={job.attempt} started_at={job.started_at} "
            f"finished_at={job.finished_at} next_retry_at={job.next_retry_at}"
            for job in snapshot.jobs
        ]),
        ("dedup_states", [
            f"{state.alert_type}: last_status={state.last_status} last_signature={state.last_signature} "
            f"last_sent_at={state.last_sent_at} updated_at={state.updated_at}"
            for state in snapshot.dedup_states
        ]),
        ("recent_events", [
            f"[{event.created_at}] {event.event_type}: {event.payload}" for event in snapshot.recent_events
        ]),
    ):
        print(f"  {title}:")
        for line in lines:
            print(f"    - {line}")
        if not lines:
            print("    (none)")
    return 0


_run_scheduler_command = _group(
    "scheduler", "scheduler idx-tick|status", {"idx-tick": _run_scheduler_idx_tick, "status": _run_scheduler_status}
)


def _run_telegram_poll(app, argv: list[str]) -> int:
    """Read and answer the waiting Telegram messages once."""
    result = app.telegram_inbound_control_plane.poll_once()
    if result.polling_failed:
        print(f"telegram poll: FAILED -- {result.polling_error}")
        return 1
    if not result.updates:
        print(f"telegram poll: OK -- no new updates (last_update_id={result.last_update_id})")
        return 0
    print(f"telegram poll: OK -- {len(result.updates)} update(s) processed")
    for outcome in result.updates:
        print(
            f"  update_id={outcome.update_id} chat_id={outcome.chat_id} "
            f"command={outcome.command!r} status={outcome.status} "
            f"({'replied' if outcome.reply_sent else 'no reply'})" + (f" -- {outcome.detail}" if outcome.detail else "")
        )
    print(f"  last_update_id={result.last_update_id}")
    return 0


def _run_telegram_status(app, argv: list[str]) -> int:
    allowed = sorted(app.telegram_allowlist_policy.allowed_chat_ids)
    if allowed:
        print(f"Allowlist: {len(allowed)} chat id(s) authorized: {', '.join(allowed)}")
    else:
        print("Allowlist: EMPTY -- fails closed, every inbound chat is REJECTED_UNAUTHORIZED")
    try:
        state = app.telegram_inbound_state_repository.get()
        recent = app.telegram_command_audit_repository.list_recent(limit=5)
    except RepositoryError as exc:
        print(
            "Polling state and recent commands: UNAVAILABLE -- telegram_control tables are not migrated "
            f"(run 'python main.py init'). Detail: {exc}"
        )
        return 1
    if state is None:
        print("Polling state: no offset recorded yet -- 'telegram poll' has never run")
    else:
        print(f"Polling state: last_update_id={state.last_update_id} (updated_at={state.updated_at})")
    print(f"Recent commands (most recent {len(recent)}):" if recent else "Recent commands: none recorded yet")
    for row in recent:
        print(
            f"  [{row.received_at}] chat_id={row.chat_id} command={row.command!r} status={row.status}"
            + (f" -- {row.detail}" if row.detail else "")
        )
    return 0


_run_telegram_command = _group(
    "telegram", "telegram poll|status", {"poll": _run_telegram_poll, "status": _run_telegram_status}
)


# ----------------------------------------------- recommendation, brief, journal


def _latest_snapshot_for_symbol(app, symbol: str) -> Optional[RankingSnapshot]:
    """The symbol's row in the newest scan."""
    rows = app.snapshot_repository.list_latest()
    return next((row for row in rows if row.symbol.upper() == symbol.upper()), None)


def _fetch_current_price(app, symbol: str) -> Optional[float]:
    output = app.market_price_tool.execute(ToolContext(task=None, parameters={"symbol": symbol})).output
    price = output.get("price") if isinstance(output, dict) else None
    return float(price) if isinstance(price, (int, float)) and not isinstance(price, bool) else None


@_prints_usage_errors
def _run_recommendation_command(app, argv: list[str]) -> int:
    """``recommendation SYMBOL``: the symbol's row of the latest scan, for a
    person who is about to approve or skip a simulated trade."""
    symbol = _first(argv, "recommendation SYMBOL").upper()
    snapshot = _latest_snapshot_for_symbol(app, symbol)
    print(f"Recommendation -- {symbol}\n")
    if snapshot is None:
        print("No scan data found for this symbol.")
        print("Run 'python main.py scan' first, then retry.")
        return 0
    if snapshot.status == "error":
        _print_rows({
            "Signal": "DATA_ERROR", "Reason": snapshot.error_message, "Data Timestamp": snapshot.scan_time,
        }, 16)
        return 0
    policy = load_execution_policy()
    position = app.position_repository.get_open_position(DEFAULT_PAPER_ACCOUNT_ID, symbol)
    stop_loss, take_profit = (position.stop_loss, position.take_profit) if position else (None, None)
    _print_rows({
        "Signal": snapshot.recommendation,
        "Confidence": snapshot.confidence,
        "Reason": snapshot.evidence_summary,
        "Data Timestamp": snapshot.scan_time,
        "Risk": "N/A (no risk engine for individual symbols exists in this codebase)",
        "Suggested Alloc.": "N/A (choose your own via 'paper buy SYMBOL --allocation X')",
        "Estimated Cost": "N/A (supply --allocation to 'paper buy' to compute a real estimate)",
        "Fee/Tax Rates": (
            f"buy_fee={policy.buy_fee_rate} sell_fee={policy.sell_fee_rate} sell_tax={policy.sell_tax_rate}"
        ),
        "Stop Loss": "N/A" if stop_loss is None else stop_loss,
        "Take Profit": "N/A" if take_profit is None else take_profit,
        "Confirmation": "AWAITING APPROVAL (run 'python main.py paper buy/sell ...' to approve)",
    }, 16)
    return 0


def _run_brief_symbol(app, argv: list[str]) -> int:
    """``brief SYMBOL [risk flags]``. With the four risk flags it makes a new
    plan at the current price; without them it shows the latest brief."""
    from Services.decision_brief_service import RiskInputs

    flags = ("--stop-loss-pct", "--take-profit-pct", "--risk-pct", "--balance")
    usage = "brief SYMBOL [--stop-loss-pct X --take-profit-pct Y --risk-pct Z --balance W]"
    symbol = _first(argv, usage).upper()
    options = _options(argv[1:], usage, *flags, required=flags if argv[1:] else ())
    if not options:
        brief = app.decision_brief_service.get_latest_brief(symbol)
        if brief is None:
            brief = app.decision_brief_service.generate_brief(symbol, risk_inputs=None)
    else:
        stop_loss, take_profit, risk, balance = (_number(options[flag], flag) for flag in flags)
        price = _fetch_current_price(app, symbol)
        if price is None:
            print(f"Could not resolve a real current price for '{symbol}' -- cannot price a plan.")
            return 1
        brief = app.decision_brief_service.generate_brief(symbol, risk_inputs=RiskInputs(
            entry_price=price, stop_loss_percent=stop_loss, take_profit_percent=take_profit,
            risk_per_trade_percent=risk, account_balance=balance,
        ))
    print(f"Decision Brief -- {brief.symbol}\n")
    _print_rows({
        "Status": brief.status,
        "Generated At": brief.generated_at,
        **_given({"Source Snapshot": brief.source_snapshot_id, "Reason": brief.reason}),
    }, 16)
    if brief.status == "SUCCESS":
        print()
        _print_rows({
            "Entry Price": brief.entry_price,
            "Stop Loss": brief.stop_loss_price,
            "Take Profit": brief.take_profit_price,
            "Risk Amount": brief.risk_amount,
            "Position Size": brief.position_size,
            "Risk/Reward": brief.risk_reward_ratio,
        }, 16)
        print("\nThis is a plan, not an order. Run 'python main.py paper buy ...' to submit one.")
    return 0


@_prints_usage_errors
def _run_brief_command(app, argv: list[str]) -> int:
    """``brief SYMBOL ...`` or ``brief watchlist`` (every symbol, no risk flags)."""
    if _first(argv, "brief <SYMBOL|watchlist> [...]") != "watchlist":
        return _run_brief_symbol(app, argv)
    tickers = app.watchlist_repository.list_all()
    if not tickers:
        print("Watchlist is empty. Add tickers with 'python main.py watchlist add TICKER'.")
    exit_code = 0
    for ticker in tickers:
        exit_code = _run_brief_symbol(app, [ticker]) or exit_code
        print()
    return exit_code


def _print_journal_entry(entry) -> None:
    print(f"Journal Entry #{entry.entry_id} -- {entry.symbol} (brief_id={entry.brief_id})\n")
    _print_rows({
        "Decision": entry.decision,
        "Decided At": entry.decided_at,
        "Risk Policy": entry.risk_policy_status,
        **_given({"Reason": entry.risk_policy_reason, "Note": entry.note, "Planned R": entry.planned_r}),
    }, 16)
    if entry.outcome_status is not None:
        print()
        _print_rows({
            "Outcome": entry.outcome_status,
            "Exit Price": entry.exit_price,
            "Realized R": entry.realized_r,
            "Closed At": entry.closed_at,
        }, 16)
    if entry.decision == "TAKE" and entry.risk_policy_status == "ACCEPTED":
        print("\nThis is a journal record, not an order. It never created a paper order.")


def _journal_decision(decision: str) -> Handler:
    """``journal take|skip|wait BRIEF_ID [--note "..."]``."""
    usage = f'journal {decision.lower()} BRIEF_ID [--note "..."]'

    def run(app, argv: list[str]) -> int:
        brief_id = _integer(_first(argv, usage), "BRIEF_ID")
        note = _options(argv[1:], usage, "--note").get("--note")
        try:
            entry = app.journal_service.record_decision(brief_id, decision, note=note)
        except ValueError as exc:
            print(exc)
            return 1
        _print_journal_entry(entry)
        return 0

    return run


def _run_journal_close(app, argv: list[str]) -> int:
    usage = (
        "journal close ENTRY_ID --outcome OPEN|CLOSED_WIN|CLOSED_LOSS|CLOSED_BREAKEVEN "
        "--exit-price P (required unless OPEN)"
    )
    entry_id = _integer(_first(argv, usage), "ENTRY_ID")
    options = _options(argv[1:], usage, "--exit-price", required=("--outcome",))
    try:
        entry = app.journal_service.record_outcome(
            entry_id,
            outcome_status=options["--outcome"],
            exit_price=_number(options.get("--exit-price"), "--exit-price"),
        )
    except ValueError as exc:
        print(exc)
        return 1
    _print_journal_entry(entry)
    return 0


def _run_journal_show(app, argv: list[str]) -> int:
    entry_id = _integer(_first(argv, "journal show ENTRY_ID"), "ENTRY_ID")
    entry = app.journal_service.get_by_id(entry_id)
    if entry is None:
        print(f"No journal entry exists with entry_id={entry_id}.")
        return 1
    _print_journal_entry(entry)
    return 0


def _run_journal_list(app, argv: list[str]) -> int:
    entries = app.journal_service.list_by_symbol(argv[0]) if argv else app.journal_service.list_all()
    if not entries:
        print("No journal entries recorded yet.")
    for entry in entries:
        outcome = f" outcome={entry.outcome_status}" if entry.outcome_status else ""
        print(
            f"#{entry.entry_id} brief={entry.brief_id} {entry.symbol} "
            f"{entry.decision}/{entry.risk_policy_status}{outcome} @ {entry.decided_at}"
        )
    return 0


_run_journal_command = _group(
    "journal",
    "journal <take|skip|wait|close|show|list> ...",
    {
        "take": _journal_decision("TAKE"),
        "skip": _journal_decision("SKIP"),
        "wait": _journal_decision("WAIT"),
        "close": _run_journal_close,
        "show": _run_journal_show,
        "list": _run_journal_list,
    },
)


# ----------------------------------------------- risk limits, observation window

_RISK_LIMITS_USAGE = (
    "risk-limits set --capital X --max-risk-pct Y --max-daily-loss Z --max-trades N --cooldown C [--symbols A,B,C]"
)


def _run_risk_limits_show(app, argv: list[str]) -> int:
    limits = app.risk_limits_repository.get_current()
    if limits is None:
        print(f"No personal risk limits are configured yet. Set them with:\n  python main.py {_RISK_LIMITS_USAGE}")
        return 0
    print("Personal Risk Limits\n")
    _print_rows({
        "Reference Capital": limits.reference_capital,
        "Max Risk / Trade": f"{limits.max_risk_per_trade_percent}%",
        "Max Daily Loss": limits.max_daily_loss,
        "Max Trades / Day": limits.max_trades_per_day,
        "Loss-Streak Cooldown": limits.loss_streak_cooldown,
        "Allowed Symbols": limits.allowed_symbols or "ALL",
        "Updated At": limits.updated_at,
    }, 22)
    return 0


def _run_risk_limits_set(app, argv: list[str]) -> int:
    options = _options(
        argv, _RISK_LIMITS_USAGE, "--symbols",
        required=("--capital", "--max-risk-pct", "--max-daily-loss", "--max-trades", "--cooldown"),
    )
    symbols = [s.strip().upper() for s in options.get("--symbols", "").split(",") if s.strip()]
    app.risk_limits_repository.save(
        updated_at=datetime.now(timezone.utc).isoformat(),
        reference_capital=_number(options["--capital"], "--capital"),
        max_risk_per_trade_percent=_number(options["--max-risk-pct"], "--max-risk-pct"),
        max_daily_loss=_number(options["--max-daily-loss"], "--max-daily-loss"),
        max_trades_per_day=_integer(options["--max-trades"], "--max-trades"),
        loss_streak_cooldown=_integer(options["--cooldown"], "--cooldown"),
        allowed_symbols=symbols or None,
    )
    return _run_risk_limits_show(app, [])


_run_risk_limits_command = _group(
    "risk-limits", "risk-limits <set|show> [...]", {"set": _run_risk_limits_set, "show": _run_risk_limits_show}
)


def _print_observation_window(window) -> None:
    print(f"Observation Window #{window.window_id} [{window.status}]\n")
    _print_rows({
        "Start At": window.start_at,
        "End At": window.end_at,
        "Timezone": window.timezone,
        **_given({"Note": window.note}),
        "Created At": window.created_at,
        **_given({"Closed At": window.closed_at}),
    }, 11)


def _run_observation_window_open(app, argv: list[str]) -> int:
    options = _options(
        argv, 'observation-window open --start START --end END --timezone TZ [--note "..."]',
        "--note", required=("--start", "--end", "--timezone"),
    )
    try:
        window = app.observation_window_service.open(
            start_at=options["--start"], end_at=options["--end"],
            timezone_name=options["--timezone"], note=options.get("--note"),
        )
    except ValueError as exc:
        print(exc)
        return 1
    _print_observation_window(window)
    return 0


def _run_observation_window_show(app, argv: list[str]) -> int:
    window = app.observation_window_service.get_current()
    if window is None:
        print("No observation window is currently ACTIVE.")
        return 0
    _print_observation_window(window)
    return 0


def _run_observation_window_close(app, argv: list[str]) -> int:
    """``close [WINDOW_ID]``; without an id, the active window."""
    window_id = _integer(argv[0] if argv else None, "WINDOW_ID")
    try:
        window = app.observation_window_service.close(window_id)
    except ValueError as exc:
        print(exc)
        return 1
    _print_observation_window(window)
    return 0


_run_observation_window_command = _group(
    "observation-window",
    "observation-window <open|show|close> ...",
    {
        "open": _run_observation_window_open,
        "show": _run_observation_window_show,
        "close": _run_observation_window_close,
    },
)


# ------------------------------------------------------------- paper trading


def _compute_allocation_quantity(cash: float, allocation: float, price: float, lot_size: int) -> int:
    """Shares that ``allocation`` (0.05 = 5%) of ``cash`` buys, rounded down to whole lots."""
    if cash <= 0 or allocation <= 0 or price <= 0 or lot_size <= 0:
        return 0
    return math.floor(cash * allocation / price) // lot_size * lot_size


def _run_post_trade_snapshot_and_reconciliation(app, account_id: str) -> int:
    """Store a portfolio snapshot, then check that cash, positions and trades
    agree. A failed snapshot (no price) does not undo the trade; an
    inconsistent account is exit code 1."""
    try:
        app.portfolio_snapshot_service.take_snapshot(account_id)
    except Exception:
        logger.error(
            "Portfolio snapshot failed for account_id=%s. The trade stays stored.", account_id, exc_info=True
        )
    result = app.reconciliation_engine.reconcile_account(account_id)
    if result.consistent:
        return 0
    print("RECONCILIATION FAILURE: account state is INCONSISTENT.")
    for violation in result.violations:
        print(f"  - {violation}")
    logger.error("Reconciliation FAILED for account_id=%s: %s", account_id, result.violations)
    return 1


def _parse_paper_order(argv: list[str], value_flag: str) -> dict:
    """``SYMBOL <value_flag> X [--executed-at TIME] [--stop-loss PRICE]``."""
    action = "buy" if value_flag == "--allocation" else "sell"
    usage = f"paper {action} SYMBOL {value_flag} X [--executed-at TIMESTAMP] [--stop-loss PRICE]"
    options = _strict_options(argv[1:], value_flag, "--executed-at", "--stop-loss")
    if not argv or argv[0].startswith("--") or options is None or value_flag not in options:
        raise _UsageError(f"Usage: python main.py {usage}")
    value, stop_loss = (_number(options.get(flag), flag) for flag in (value_flag, "--stop-loss"))
    for flag, number in ((value_flag, value), ("--stop-loss", stop_loss)):
        if number is not None and number <= 0:
            raise _UsageError(f"Invalid {flag} value: {options[flag]!r} (must be a number > 0)")
    executed_at = options.get("--executed-at") or datetime.now(timezone.utc).isoformat()
    try:
        datetime.fromisoformat(executed_at)
    except ValueError:
        raise _UsageError(f"Invalid --executed-at value: {executed_at!r} (must be an ISO-8601 timestamp)") from None
    return {"symbol": argv[0].upper(), "value": value, "stop_loss": stop_loss, "executed_at": executed_at}


def _run_paper_order_command(app, argv: list[str], action: str) -> int:
    """``paper buy SYMBOL --allocation X`` / ``paper sell SYMBOL --quantity N``.

    Submits one simulated order for the default account at the current market
    price. It needs a scan result of the symbol as evidence; typing the command
    is the approval. X is the share of the account's cash (0.05 = 5%).
    """
    order = _parse_paper_order(argv, "--allocation" if action == "BUY" else "--quantity")
    symbol = order["symbol"]
    account = app.account_repository.get_by_id(DEFAULT_PAPER_ACCOUNT_ID)
    if account is None:
        print(f"Account '{DEFAULT_PAPER_ACCOUNT_ID}' not found. Run 'python main.py init' first.")
        return 1
    snapshot = _latest_snapshot_for_symbol(app, symbol)
    if snapshot is None or snapshot.status == "error":
        print(
            f"No usable recommendation for {symbol}. Run 'python main.py scan' then "
            f"'python main.py recommendation {symbol}' before approving a trade."
        )
        return 1
    price = _fetch_current_price(app, symbol)
    if price is None:
        print(f"Could not obtain a real current price for {symbol}. Order not submitted.")
        return 1

    quantity = order["value"]
    note = ""
    if action == "BUY":
        lot_size = load_execution_policy().lot_size
        quantity = _compute_allocation_quantity(account.cash, order["value"], price, lot_size)
        note = f" (allocation {order['value']:.2%} of actual cash {account.cash})"
        if quantity <= 0:
            print(
                f"Allocation {order['value']:.2%} of cash {account.cash} at price {price} does not afford "
                f"even one IDX lot ({lot_size} shares). Order not submitted."
            )
            return 1
    print(f"Estimated: {action} {quantity} shares of {symbol} @ {price}{note}")
    print(f"Typing 'paper {action.lower()}' is the explicit user approval -- submitting now.")
    try:
        trade = app.paper_trading_engine.submit_order(
            account_id=account.account_id,
            symbol=symbol,
            action=action,
            quantity=quantity,
            requested_price=price,
            executed_at=order["executed_at"],
            signal_evidence=snapshot,
            user_approval=True,
            idempotency_key=f"cli-{action.lower()}-{symbol}-{uuid.uuid4()}",
            stop_loss=order["stop_loss"],
        )
    except ValidationError as exc:
        print(f"Order rejected: {exc.message} (reason={exc.details.get('reason')})")
        return 1
    print("Order FILLED.")
    _print_rows(_attributes(trade, "trade_id order_id symbol action quantity fill_price fee tax executed_at"), 11, "  ")
    return _run_post_trade_snapshot_and_reconciliation(app, account.account_id)


@_prints_usage_errors
def _run_paper_command(app, argv: list[str]) -> int:
    action = argv[0].upper() if argv else ""
    if action not in ("BUY", "SELL"):
        raise _UsageError(
            "Usage: python main.py paper buy SYMBOL --allocation X | paper sell SYMBOL --quantity N"
        )
    return _run_paper_order_command(app, argv[1:], action)


def _run_portfolio_command(app, argv: list[str]) -> int:
    positions = app.position_repository.list_by_account(DEFAULT_PAPER_ACCOUNT_ID)
    print(f"Portfolio ({len(positions)} position(s)):" if positions else "No positions.")
    for position in positions:
        print(
            f"  {position.symbol}  qty={position.quantity}  avg_price={position.average_price}  "
            f"status={position.status}  realized_pnl={position.realized_pnl}"
        )
        if position.status != "open":
            continue
        try:
            value = app.unrealized_pnl_engine.calculate(position)
        except ValidationError:
            print("      market_price=N/A  unrealized_pnl=N/A (no current market price available)")
            continue
        print(
            f"      market_price={value.market_price}  unrealized_pnl={value.unrealized_pnl}  "
            f"as_of={value.market_timestamp}"
        )
    return 0


def _run_account_command(app, argv: list[str]) -> int:
    account = app.account_repository.get_by_id(DEFAULT_PAPER_ACCOUNT_ID)
    if account is None:
        print(f"Account '{DEFAULT_PAPER_ACCOUNT_ID}' not found. Run 'python main.py init' first.")
        return 1
    print(f"Account -- {account.account_id}")
    _print_rows({
        "name": account.account_name,
        **_attributes(account, "mode currency asset_class cash equity buying_power created_at updated_at"),
    }, 13, "  ")
    return 0


def _run_orders_command(app, argv: list[str]) -> int:
    orders = app.order_repository.list_by_account(DEFAULT_PAPER_ACCOUNT_ID)
    print(f"Orders ({len(orders)}):" if orders else "No orders.")
    for order in orders:
        print(
            f"  order_id={order.order_id}  symbol={order.symbol}  action={order.action}  "
            f"quantity={order.quantity}  status={order.status}  reason={order.reason}\n"
            f"      filled_price={order.filled_price}  filled_quantity={order.filled_quantity}  "
            f"filled_at={order.filled_at}"
        )
    return 0


def _run_trades_command(app, argv: list[str]) -> int:
    trades = app.trade_repository.list_by_account(DEFAULT_PAPER_ACCOUNT_ID)
    print(f"Trades ({len(trades)}):" if trades else "No trades.")
    for trade in trades:
        print(
            f"  trade_id={trade.trade_id}  order_id={trade.order_id}  symbol={trade.symbol}  "
            f"action={trade.action}  quantity={trade.quantity}  fill_price={trade.fill_price}\n"
            f"      fee={trade.fee}  tax={trade.tax}  executed_at={trade.executed_at}"
        )
    return 0


#: Commands that need the wired application: name -> handler(app, arguments).
_COMMANDS = {
    "account": _run_account_command,
    "brief": _run_brief_command,
    "journal": _run_journal_command,
    "observation-window": _run_observation_window_command,
    "orders": _run_orders_command,
    "paper": _run_paper_command,
    "portfolio": _run_portfolio_command,
    "recommendation": _run_recommendation_command,
    "report": _run_report_command,
    "risk-limits": _run_risk_limits_command,
    "scan": _run_scan_command,
    "scheduler": _run_scheduler_command,
    "sustained-use-final": _run_sustained_use_final_command,
    "telegram": _run_telegram_command,
    "trades": _run_trades_command,
    "v2": _run_v2_command,
    "watchlist": _run_watchlist_command,
}
#: Commands that must work before the database and the settings are in order.
_STANDALONE_COMMANDS = {
    "backup": _run_backup_command,
    "doctor": lambda argv: run_doctor_command(),
    "init": lambda argv: run_init(),
}


def main(argv: list[str]) -> int:
    """Run one command and return its exit code (2: no such command)."""
    name = argv[0] if argv else ""
    if name in _STANDALONE_COMMANDS:
        return _STANDALONE_COMMANDS[name](argv[1:])
    if name in _COMMANDS:
        with build_application() as app:
            return _COMMANDS[name](app, argv[1:])
    print(f"Unknown command: {name!r}." if argv else "Usage: python main.py COMMAND")
    print(f"Commands: {' '.join(sorted({**_COMMANDS, **_STANDALONE_COMMANDS}))}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
