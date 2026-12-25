"""SustainedUseReviewService: collects the evidence of one observation window.

It reads scheduler runs, audit events, briefs, journal entries and snapshots, and
writes nothing. It makes no recommendation; the decision is for a human.
The window has local times in ``window.timezone`` and stored timestamps are UTC, so
``_utc_bounds`` converts first. Both ends of the window are inclusive.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo

from Business.reconciliation_engine import ReconciliationEngine
from Core.exceptions import ValidationError
from Database.models import (
    AuditEvent,
    DecisionBrief,
    JournalEntry,
    NotificationDedupState,
    ObservationWindow,
    PortfolioSnapshot,
    SchedulerJobRun,
    TelegramCommandAudit,
)
from Repository.persistence.audit_event_repository import AuditEventRepository
from Repository.persistence.decision_brief_repository import DecisionBriefRepository
from Repository.persistence.journal_repository import JournalRepository
from Repository.persistence.notification_dedup_repository import NotificationDedupRepository
from Repository.persistence.observation_window_repository import ObservationWindowRepository
from Repository.persistence.portfolio_snapshot_repository import PortfolioSnapshotRepository
from Repository.persistence.scheduler_state_repository import SchedulerStateRepository
from Repository.persistence.telegram_command_audit_repository import (
    TelegramCommandAuditRepository,
)
from Services.paper_review_service import PaperReviewService

STATUS_AVAILABLE = "AVAILABLE"
#: The source, or the ``account_id`` it needs, was not given to the service.
STATUS_NOT_AVAILABLE = "NOT_AVAILABLE"
#: The source exists, but has no rows in this window.
STATUS_INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
#: Outside this program: an investigation of a real broker or market.
STATUS_EXTERNAL_BLOCKED = "EXTERNAL_BLOCKED"

#: A summary of the sections, not a recommendation.
OVERALL_COMPLETE_EVIDENCE = "COMPLETE_EVIDENCE"
OVERALL_PARTIAL_EVIDENCE = "PARTIAL_EVIDENCE"

_SCHEDULER_STATUS_SUCCESS = "SUCCESS"
_SCHEDULER_STATUS_FAILED = "FAILED"
_SCHEDULER_STATUS_RUNNING = "RUNNING"

_EVENT_NOTIFICATION_SENT = "notification_sent"
_EVENT_NOTIFICATION_SUPPRESSED = "notification_suppressed"
_EVENT_NOTIFICATION_FAILED = "notification_failed"
_EVENT_FRESHNESS_DEGRADED = "freshness_degraded"
_EVENT_FRESHNESS_RECOVERED = "freshness_recovered"

#: Parts of the reason text written by ``NotificationDedupPolicy``, in lower case. If
#: that text changes, suppressed alerts are counted as "other".
_REASON_FRAGMENT_NO_CHANGE = "signature unchanged"
_REASON_FRAGMENT_RATE_LIMITED = "rate limit"

#: ``PortfolioSnapshot.valuation_status`` values.
_VALUATION_FRESH = "FRESH"
_VALUATION_STALE = "STALE"

KNOWN_LIMITATIONS: Tuple[str, ...] = (
    "No command records a brief approval yet, so the approved, linked-order "
    "and linked-trade counts of the paper review are always 0.",
    "Strategy/market-regime breakdowns reused from PaperReviewService "
    "(when available) reflect StrategyPerformanceService/"
    "MarketRegimeAttributionService's own account-wide history, not a "
    "computation scoped to this window -- neither engine accepts a date "
    "range today.",
)


def _utc_bounds(window: ObservationWindow) -> Tuple[str, str]:
    """The window as UTC strings, comparable with the stored UTC timestamps.

    An operator types local times ("2026-08-24T00:00:00", Asia/Jakarta).
    """

    def utc(value: str) -> str:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=ZoneInfo(window.timezone))
        return moment.astimezone(timezone.utc).isoformat()

    return utc(window.start_at), utc(window.end_at)


@dataclass(frozen=True)
class WindowMetadata:
    """The reviewed window, with the times as the operator typed them."""

    window_id: int
    start_at: str
    end_at: str
    timezone: str
    window_status: str


@dataclass(frozen=True)
class AvailabilityEvidence:
    """Scheduler runs whose IDX trading date falls inside the window."""

    status: str
    scheduled_job_count: int
    success_count: int
    failure_count: int
    running_count: int
    job_runs: Tuple[SchedulerJobRun, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DataFreshnessEvidence:
    """Freshness events, and snapshot counts by valuation status.

    The counts need a snapshot repository and an ``account_id``;
    ``valuation_snapshot_status`` tells whether they were available.
    """

    status: str
    valuation_snapshot_status: str
    fresh_snapshot_count: int
    stale_snapshot_count: int
    unavailable_snapshot_count: int
    freshness_degraded_events: Tuple[AuditEvent, ...] = field(default_factory=tuple)
    freshness_recovered_events: Tuple[AuditEvent, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AlertUsefulnessEvidence:
    """Alerts that were sent, suppressed or failed, and Telegram commands received.

    ``dedup_states`` is the current state, not the state inside the window.
    """

    status: str
    sent_count: int
    suppress_no_change_count: int
    suppress_rate_limited_count: int
    other_suppressed_count: int
    failed_count: int
    notification_events: Tuple[AuditEvent, ...] = field(default_factory=tuple)
    telegram_status: str = STATUS_NOT_AVAILABLE
    command_audit_count: int = 0
    command_audits: Tuple[TelegramCommandAudit, ...] = field(default_factory=tuple)
    dedup_states: Tuple[NotificationDedupState, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PlanJournalAdherenceEvidence:
    """Briefs and journal entries of the window.

    The paper counts and ``adherence_summary`` come from ``PaperReviewService`` and are
    None without that service or an ``account_id``.
    """

    status: str
    briefs_in_window: Tuple[DecisionBrief, ...] = field(default_factory=tuple)
    brief_status_counts: Dict[str, int] = field(default_factory=dict)
    journal_entries_in_window: Tuple[JournalEntry, ...] = field(default_factory=tuple)
    take_count: int = 0
    skip_count: int = 0
    wait_count: int = 0
    paper_review_status: str = STATUS_NOT_AVAILABLE
    approved_paper_count: Optional[int] = None
    linked_order_count: Optional[int] = None
    linked_trade_count: Optional[int] = None
    adherence_summary: Optional[Dict[str, int]] = None


@dataclass(frozen=True)
class PaperReconciliationEvidence:
    """Result of ``ReconciliationEngine`` for the whole account, not only the window.

    Without a starting cash value the cash check is listed in ``not_verifiable``.
    """

    status: str
    account_id: Optional[str] = None
    consistent: Optional[bool] = None
    violations: Tuple[str, ...] = field(default_factory=tuple)
    not_verifiable: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DrawdownProcessEvidence:
    """Portfolio snapshots of the account taken inside the window."""

    status: str
    account_id: Optional[str] = None
    records: Tuple[PortfolioSnapshot, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class StrategyRegimeEvidence:
    """Results per strategy and market regime, over the whole account history."""

    status: str
    account_id: Optional[str] = None
    strategy_breakdown: Union[Dict[str, object], str, None] = None
    market_regime_breakdown: Union[Dict[str, object], str, None] = None


@dataclass(frozen=True)
class EvidenceLimitation:
    """One named gap in the evidence."""

    dimension: str
    status: str
    detail: str


@dataclass(frozen=True)
class SustainedUseReviewResult:
    """All evidence of one window, without a recommendation."""

    window: WindowMetadata
    generated_at: str
    availability: AvailabilityEvidence
    data_freshness: DataFreshnessEvidence
    alert_usefulness: AlertUsefulnessEvidence
    plan_journal_adherence: PlanJournalAdherenceEvidence
    paper_reconciliation: PaperReconciliationEvidence
    drawdown_process: DrawdownProcessEvidence
    strategy_regime: StrategyRegimeEvidence
    known_limitations: Tuple[EvidenceLimitation, ...]
    overall_evidence_status: str


class SustainedUseReviewService:
    """Builds a ``SustainedUseReviewResult`` from stored rows.

    Only the first three repositories are required. A section without its source is
    reported as ``NOT_AVAILABLE``.
    """

    def __init__(
        self,
        observation_window_repository: ObservationWindowRepository,
        scheduler_state_repository: SchedulerStateRepository,
        audit_event_repository: AuditEventRepository,
        notification_dedup_repository: Optional[NotificationDedupRepository] = None,
        telegram_command_audit_repository: Optional[TelegramCommandAuditRepository] = None,
        decision_brief_repository: Optional[DecisionBriefRepository] = None,
        journal_repository: Optional[JournalRepository] = None,
        paper_review_service: Optional[PaperReviewService] = None,
        reconciliation_engine: Optional[ReconciliationEngine] = None,
        portfolio_snapshot_repository: Optional[PortfolioSnapshotRepository] = None,
    ) -> None:
        self._window_repository = observation_window_repository
        self._scheduler_state_repository = scheduler_state_repository
        self._audit_event_repository = audit_event_repository
        self._notification_dedup_repository = notification_dedup_repository
        self._telegram_command_audit_repository = telegram_command_audit_repository
        self._decision_brief_repository = decision_brief_repository
        self._journal_repository = journal_repository
        self._paper_review_service = paper_review_service
        self._reconciliation_engine = reconciliation_engine
        self._portfolio_snapshot_repository = portfolio_snapshot_repository

    def generate_review(
        self,
        *,
        window_id: Optional[int] = None,
        account_id: Optional[str] = None,
        starting_cash: Optional[float] = None,
    ) -> SustainedUseReviewResult:
        """Collect the evidence of one window.

        Args:
            window_id: Defaults to the active window.
            account_id: Needed for the reconciliation, drawdown, strategy and paper review
                sections. Without it they are ``NOT_AVAILABLE``.
            starting_cash: Passed to the reconciliation of cash and trades.

        Raises:
            ValidationError: If the window does not exist or no window is active.
            RepositoryError: If the database fails.
        """
        window = self._resolve_window(window_id)

        availability = self._availability(window)
        data_freshness = self._data_freshness(window, account_id)
        alert_usefulness = self._alert_usefulness(window)

        paper_review = self._maybe_paper_review(window, account_id)
        plan_journal_adherence = self._plan_journal_adherence(window, paper_review)
        strategy_regime = self._strategy_regime(account_id, paper_review)

        paper_reconciliation = self._paper_reconciliation(account_id, starting_cash)
        drawdown_process = self._drawdown_process(window, account_id)

        sections = (
            ("availability", availability.status),
            ("data_freshness", data_freshness.valuation_snapshot_status),
            ("alert_usefulness", alert_usefulness.telegram_status),
            ("plan_journal_adherence", plan_journal_adherence.paper_review_status),
            ("paper_reconciliation", paper_reconciliation.status),
            ("drawdown_process", drawdown_process.status),
            ("strategy_regime", strategy_regime.status),
        )
        limitations = self._build_limitations(sections)

        overall_status = (
            OVERALL_COMPLETE_EVIDENCE
            if all(status == STATUS_AVAILABLE for _dim, status in sections)
            else OVERALL_PARTIAL_EVIDENCE
        )

        return SustainedUseReviewResult(
            window=WindowMetadata(
                window_id=window.window_id,
                start_at=window.start_at,
                end_at=window.end_at,
                timezone=window.timezone,
                window_status=window.status,
            ),
            generated_at=datetime.now(timezone.utc).isoformat(),
            availability=availability,
            data_freshness=data_freshness,
            alert_usefulness=alert_usefulness,
            plan_journal_adherence=plan_journal_adherence,
            paper_reconciliation=paper_reconciliation,
            drawdown_process=drawdown_process,
            strategy_regime=strategy_regime,
            known_limitations=limitations,
            overall_evidence_status=overall_status,
        )

    def _resolve_window(self, window_id: Optional[int]) -> ObservationWindow:
        if window_id is not None:
            window = self._window_repository.get_by_id(window_id)
            if window is None:
                raise ValidationError(
                    f"No observation window exists with window_id={window_id}.",
                    details={"window_id": window_id},
                )
            return window

        window = self._window_repository.get_active()
        if window is None:
            raise ValidationError(
                "No observation window is currently ACTIVE, and no window_id "
                "was supplied to review explicitly.",
                details={},
            )
        return window

    @staticmethod
    def _in_window(timestamp: Optional[str], window: ObservationWindow) -> bool:
        if timestamp is None:
            return False
        start, end = _utc_bounds(window)
        return start <= timestamp <= end

    @staticmethod
    def _trading_date_in_window(trading_date: str, window: ObservationWindow) -> bool:
        start_date = window.start_at[:10]
        end_date = window.end_at[:10]
        return start_date <= trading_date <= end_date

    def _availability(self, window: ObservationWindow) -> AvailabilityEvidence:
        all_runs = self._scheduler_state_repository.list_all()
        runs = [r for r in all_runs if self._trading_date_in_window(r.trading_date, window)]
        runs.sort(key=lambda r: (r.trading_date, r.job_type))

        return AvailabilityEvidence(
            status=STATUS_AVAILABLE,
            scheduled_job_count=len(runs),
            success_count=sum(1 for r in runs if r.status == _SCHEDULER_STATUS_SUCCESS),
            failure_count=sum(1 for r in runs if r.status == _SCHEDULER_STATUS_FAILED),
            running_count=sum(1 for r in runs if r.status == _SCHEDULER_STATUS_RUNNING),
            job_runs=tuple(runs),
        )

    def _events_in_window(
        self, window: ObservationWindow, event_types: frozenset
    ) -> List[AuditEvent]:
        all_events = self._audit_event_repository.list_all()
        events = [
            e
            for e in all_events
            if e.event_type in event_types and self._in_window(e.created_at, window)
        ]
        events.sort(key=lambda e: (e.created_at, e.id or 0))
        return events

    def _data_freshness(
        self, window: ObservationWindow, account_id: Optional[str]
    ) -> DataFreshnessEvidence:
        degraded = tuple(
            self._events_in_window(window, frozenset({_EVENT_FRESHNESS_DEGRADED}))
        )
        recovered = tuple(
            self._events_in_window(window, frozenset({_EVENT_FRESHNESS_RECOVERED}))
        )

        if self._portfolio_snapshot_repository is None or account_id is None:
            return DataFreshnessEvidence(
                status=STATUS_AVAILABLE,
                valuation_snapshot_status=STATUS_NOT_AVAILABLE,
                fresh_snapshot_count=0,
                stale_snapshot_count=0,
                unavailable_snapshot_count=0,
                freshness_degraded_events=degraded,
                freshness_recovered_events=recovered,
            )

        snapshots = self._portfolio_snapshot_repository.list_by_account(account_id)
        snapshots = [s for s in snapshots if self._in_window(s.timestamp, window)]

        return DataFreshnessEvidence(
            status=STATUS_AVAILABLE,
            valuation_snapshot_status=STATUS_AVAILABLE,
            fresh_snapshot_count=sum(1 for s in snapshots if s.valuation_status == _VALUATION_FRESH),
            stale_snapshot_count=sum(1 for s in snapshots if s.valuation_status == _VALUATION_STALE),
            unavailable_snapshot_count=sum(1 for s in snapshots if s.valuation_status is None),
            freshness_degraded_events=degraded,
            freshness_recovered_events=recovered,
        )

    @staticmethod
    def _classify_suppression(event: AuditEvent) -> str:
        if not event.payload:
            return "OTHER"
        try:
            payload = json.loads(event.payload)
        except (TypeError, ValueError):
            return "OTHER"
        reason = (payload or {}).get("reason") or ""
        reason = reason.lower()
        if _REASON_FRAGMENT_NO_CHANGE in reason:
            return "SUPPRESS_NO_CHANGE"
        if _REASON_FRAGMENT_RATE_LIMITED in reason:
            return "SUPPRESS_RATE_LIMITED"
        return "OTHER"

    def _alert_usefulness(self, window: ObservationWindow) -> AlertUsefulnessEvidence:
        events = self._events_in_window(
            window,
            frozenset(
                {
                    _EVENT_NOTIFICATION_SENT,
                    _EVENT_NOTIFICATION_SUPPRESSED,
                    _EVENT_NOTIFICATION_FAILED,
                }
            ),
        )
        sent = sum(1 for e in events if e.event_type == _EVENT_NOTIFICATION_SENT)
        failed = sum(1 for e in events if e.event_type == _EVENT_NOTIFICATION_FAILED)

        suppressed = [e for e in events if e.event_type == _EVENT_NOTIFICATION_SUPPRESSED]
        no_change = sum(1 for e in suppressed if self._classify_suppression(e) == "SUPPRESS_NO_CHANGE")
        rate_limited = sum(
            1 for e in suppressed if self._classify_suppression(e) == "SUPPRESS_RATE_LIMITED"
        )
        other_suppressed = len(suppressed) - no_change - rate_limited

        if self._telegram_command_audit_repository is None:
            telegram_status = STATUS_NOT_AVAILABLE
            command_audits: Tuple[TelegramCommandAudit, ...] = tuple()
        else:
            all_commands = self._telegram_command_audit_repository.list_all()
            commands = [c for c in all_commands if self._in_window(c.received_at, window)]
            commands.sort(key=lambda c: (c.received_at, c.id or 0))
            telegram_status = STATUS_AVAILABLE
            command_audits = tuple(commands)

        dedup_states: Tuple[NotificationDedupState, ...] = (
            tuple(self._notification_dedup_repository.list_all())
            if self._notification_dedup_repository is not None
            else tuple()
        )

        return AlertUsefulnessEvidence(
            status=STATUS_AVAILABLE,
            sent_count=sent,
            suppress_no_change_count=no_change,
            suppress_rate_limited_count=rate_limited,
            other_suppressed_count=other_suppressed,
            failed_count=failed,
            notification_events=tuple(events),
            telegram_status=telegram_status,
            command_audit_count=len(command_audits),
            command_audits=command_audits,
            dedup_states=dedup_states,
        )

    def _maybe_paper_review(self, window: ObservationWindow, account_id: Optional[str]):
        if self._paper_review_service is None or account_id is None:
            return None
        return self._paper_review_service.review(
            account_id, since=_utc_bounds(window)[0], until=_utc_bounds(window)[1]
        )

    def _plan_journal_adherence(
        self, window: ObservationWindow, paper_review
    ) -> PlanJournalAdherenceEvidence:
        briefs: Tuple[DecisionBrief, ...] = tuple()
        brief_status_counts: Dict[str, int] = {}
        if self._decision_brief_repository is not None:
            all_briefs = self._decision_brief_repository.list_all()
            in_window = [b for b in all_briefs if self._in_window(b.generated_at, window)]
            in_window.sort(key=lambda b: b.brief_id)
            briefs = tuple(in_window)
            for b in in_window:
                brief_status_counts[b.status] = brief_status_counts.get(b.status, 0) + 1

        entries: Tuple[JournalEntry, ...] = tuple()
        take_count = skip_count = wait_count = 0
        if self._journal_repository is not None:
            all_entries = self._journal_repository.list_all()
            in_window_entries = [e for e in all_entries if self._in_window(e.decided_at, window)]
            in_window_entries.sort(key=lambda e: e.entry_id)
            entries = tuple(in_window_entries)
            take_count = sum(1 for e in in_window_entries if e.decision == "TAKE")
            skip_count = sum(1 for e in in_window_entries if e.decision == "SKIP")
            wait_count = sum(1 for e in in_window_entries if e.decision == "WAIT")

        status = (
            STATUS_AVAILABLE
            if (self._decision_brief_repository is not None or self._journal_repository is not None)
            else STATUS_NOT_AVAILABLE
        )

        if paper_review is None:
            return PlanJournalAdherenceEvidence(
                status=status,
                briefs_in_window=briefs,
                brief_status_counts=brief_status_counts,
                journal_entries_in_window=entries,
                take_count=take_count,
                skip_count=skip_count,
                wait_count=wait_count,
                paper_review_status=STATUS_NOT_AVAILABLE,
            )

        return PlanJournalAdherenceEvidence(
            status=status,
            briefs_in_window=briefs,
            brief_status_counts=brief_status_counts,
            journal_entries_in_window=entries,
            take_count=take_count,
            skip_count=skip_count,
            wait_count=wait_count,
            paper_review_status=STATUS_AVAILABLE,
            approved_paper_count=paper_review.approved_paper_count,
            linked_order_count=paper_review.linked_order_count,
            linked_trade_count=paper_review.linked_trade_count,
            adherence_summary=dict(paper_review.adherence_summary),
        )

    def _paper_reconciliation(
        self, account_id: Optional[str], starting_cash: Optional[float]
    ) -> PaperReconciliationEvidence:
        if self._reconciliation_engine is None or account_id is None:
            return PaperReconciliationEvidence(status=STATUS_NOT_AVAILABLE, account_id=account_id)

        result = self._reconciliation_engine.reconcile_account(
            account_id, starting_cash=starting_cash
        )
        return PaperReconciliationEvidence(
            status=STATUS_AVAILABLE,
            account_id=account_id,
            consistent=result.consistent,
            violations=tuple(result.violations),
            not_verifiable=tuple(result.not_verifiable),
        )

    def _drawdown_process(
        self, window: ObservationWindow, account_id: Optional[str]
    ) -> DrawdownProcessEvidence:
        if self._portfolio_snapshot_repository is None or account_id is None:
            return DrawdownProcessEvidence(status=STATUS_NOT_AVAILABLE, account_id=account_id)

        snapshots = self._portfolio_snapshot_repository.list_by_account(account_id)
        in_window = [s for s in snapshots if self._in_window(s.timestamp, window)]
        in_window.sort(key=lambda s: s.snapshot_id)

        status = STATUS_AVAILABLE if in_window else STATUS_INSUFFICIENT_DATA
        return DrawdownProcessEvidence(
            status=status, account_id=account_id, records=tuple(in_window)
        )

    def _strategy_regime(self, account_id: Optional[str], paper_review) -> StrategyRegimeEvidence:
        if paper_review is None:
            return StrategyRegimeEvidence(status=STATUS_NOT_AVAILABLE, account_id=account_id)

        return StrategyRegimeEvidence(
            status=STATUS_AVAILABLE,
            account_id=account_id,
            strategy_breakdown=paper_review.strategy_breakdown,
            market_regime_breakdown=paper_review.market_regime_breakdown,
        )

    def _build_limitations(
        self, sections: Tuple[Tuple[str, str], ...]
    ) -> Tuple[EvidenceLimitation, ...]:
        limitations: List[EvidenceLimitation] = []
        for dimension, status in sections:
            if status == STATUS_NOT_AVAILABLE:
                limitations.append(
                    EvidenceLimitation(
                        dimension=dimension,
                        status=STATUS_NOT_AVAILABLE,
                        detail=(
                            f"'{dimension}' evidence was not computed: the collaborator "
                            "and/or account_id needed for this dimension was not supplied "
                            "to SustainedUseReviewService."
                        ),
                    )
                )
            elif status == STATUS_INSUFFICIENT_DATA:
                limitations.append(
                    EvidenceLimitation(
                        dimension=dimension,
                        status=STATUS_INSUFFICIENT_DATA,
                        detail=(
                            f"'{dimension}' evidence was not computed: the required "
                            "collaborator is available, but no matching persisted "
                            "records exist within this observation window yet."
                        ),
                    )
                )

        limitations.append(
            EvidenceLimitation(
                dimension="broker_live_market_investigation",
                status=STATUS_EXTERNAL_BLOCKED,
                detail=(
                    "A real market/broker investigation is explicitly out of scope "
                    "for Phase H Task 2 by design -- it is a separate, future, "
                    "human-authorized decision, never attempted by this service."
                ),
            )
        )

        for detail in KNOWN_LIMITATIONS:
            limitations.append(
                EvidenceLimitation(dimension="methodology", status=STATUS_AVAILABLE, detail=detail)
            )

        return tuple(limitations)