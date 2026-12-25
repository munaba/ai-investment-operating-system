"""PaperReviewService: a read-only review of the decisions in a period.

It follows each journal decision to its brief, paper approval, order and trade, and
adds results per strategy and per market regime. A value that cannot be computed is
``NOT_AVAILABLE`` (its source was not given to this service), never a guess.
No code writes ``brief_approvals`` rows any more, so only old rows can link a
decision to an order.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Union

from Business.market_regime_attribution_service import MarketRegimeAttributionService
from Business.market_regime_performance_engine import MarketRegimePerformanceStatistics
from Business.strategy_performance_service import StrategyPerformanceService
from Business.strategy_performance_engine import StrategyPerformanceStatistics
from Core.exceptions import ValidationError
from Database.models import JournalEntry
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.brief_approval_repository import BriefApprovalRepository
from Repository.persistence.decision_brief_repository import DecisionBriefRepository
from Repository.persistence.journal_repository import JournalRepository
from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.portfolio_snapshot_repository import (
    PortfolioSnapshotRepository,
)
from Repository.persistence.trade_repository import TradeRepository
from Services.journal_service import DECISION_SKIP, DECISION_TAKE, DECISION_WAIT

#: The source for this value was not given to the service.
NOT_AVAILABLE = "NOT_AVAILABLE"

#: The source exists, but holds no data for this value yet.
INSUFFICIENT_DATA = "INSUFFICIENT_DATA"

# Whether an accepted TAKE was carried out.
#   FOLLOWED: linked to an order, and an outcome is recorded (it can still be OPEN).
#   NOT_EXECUTED: never linked to an order.
#   OUTCOME_PENDING: linked to an order, but no outcome is recorded.
#   NOT_APPLICABLE: a SKIP, a WAIT, or a TAKE that the risk limits rejected.
ADHERENCE_FOLLOWED = "FOLLOWED"
ADHERENCE_NOT_EXECUTED = "NOT_EXECUTED"
ADHERENCE_OUTCOME_PENDING = "OUTCOME_PENDING"
ADHERENCE_NOT_APPLICABLE = "NOT_APPLICABLE"

_RISK_POLICY_ACCEPTED = "ACCEPTED"

#: ``PortfolioSnapshot.valuation_status`` values.
_VALUATION_FRESH = "FRESH"
_VALUATION_STALE = "STALE"


@dataclass(frozen=True)
class DecisionTrace:
    """One decision with the ids of the rows it leads to.

    ``order_id`` and ``trade_id`` are None when the brief was never approved.
    """

    entry_id: int
    brief_id: int
    symbol: str
    decision: str
    decided_at: str
    risk_policy_status: str
    outcome_status: Optional[str]
    approved_paper: bool
    order_id: Optional[int]
    trade_id: Optional[int]
    adherence: str


@dataclass(frozen=True)
class ValuationFreshnessCounts:
    """How many portfolio snapshots in the period had fresh, stale or no valuation data.

    ``status`` is ``NOT_AVAILABLE`` when no snapshot repository was given. It is
    ``AVAILABLE`` with zero counts when there were no snapshots.
    """

    status: str
    fresh: int = 0
    stale: int = 0
    unavailable: int = 0


@dataclass(frozen=True)
class PaperReviewResult:
    """The result of one review."""

    account_id: str
    generated_at: str
    period_since: Optional[str]
    period_until: Optional[str]

    total_reviewed_decisions: int
    take_count: int
    skip_count: int
    wait_count: int

    #: Decisions whose brief has an approval, so it led to a paper order.
    approved_paper_count: int

    #: Distinct orders behind those approvals.
    linked_order_count: int

    #: All trades of those orders. One order can have several.
    linked_trade_count: int

    #: One row per decision, ordered by ``entry_id``.
    decision_traces: Tuple[DecisionTrace, ...]

    #: Per strategy, over the whole account history and not only the period.
    #: ``NOT_AVAILABLE`` when no strategy service was given.
    strategy_breakdown: Union[Dict[str, StrategyPerformanceStatistics], str]

    #: Same as ``strategy_breakdown``, per market regime.
    market_regime_breakdown: Union[Dict[str, MarketRegimePerformanceStatistics], str]

    #: Number of decisions per ``ADHERENCE_*`` value.
    adherence_summary: Dict[str, int]

    valuation_freshness: ValuationFreshnessCounts


class PaperReviewService:
    """Builds a ``PaperReviewResult`` from stored rows.

    The strategy, regime and snapshot sources are optional. Without them those parts of
    the result say ``NOT_AVAILABLE``.
    """

    def __init__(
        self,
        account_repository: AccountRepository,
        journal_repository: JournalRepository,
        decision_brief_repository: DecisionBriefRepository,
        brief_approval_repository: BriefApprovalRepository,
        order_repository: OrderRepository,
        trade_repository: TradeRepository,
        strategy_performance_service: Optional[StrategyPerformanceService] = None,
        market_regime_attribution_service: Optional[MarketRegimeAttributionService] = None,
        portfolio_snapshot_repository: Optional[PortfolioSnapshotRepository] = None,
    ) -> None:
        self._account_repository = account_repository
        self._journal_repository = journal_repository
        self._decision_brief_repository = decision_brief_repository
        self._brief_approval_repository = brief_approval_repository
        self._order_repository = order_repository
        self._trade_repository = trade_repository
        self._strategy_performance_service = strategy_performance_service
        self._market_regime_attribution_service = market_regime_attribution_service
        self._portfolio_snapshot_repository = portfolio_snapshot_repository

    def review(
        self,
        account_id: str,
        *,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> PaperReviewResult:
        """Review the decisions of a period.

        Journal entries belong to no account, so ``account_id`` does not filter the
        decisions. It only scopes the strategy, regime and valuation parts.

        Args:
            since: Inclusive ISO-8601 lower bound, compared as text with UTC timestamps.
            until: Exclusive ISO-8601 upper bound, compared the same way.

        Raises:
            ValidationError: If the account does not exist.
            RepositoryError: If the database fails.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build paper review: account {account_id} not found",
                details={"account_id": account_id},
            )

        entries = self._reviewed_entries(since, until)

        take_count = sum(1 for e in entries if e.decision == DECISION_TAKE)
        skip_count = sum(1 for e in entries if e.decision == DECISION_SKIP)
        wait_count = sum(1 for e in entries if e.decision == DECISION_WAIT)

        traces: List[DecisionTrace] = []
        adherence_summary: Dict[str, int] = {
            ADHERENCE_FOLLOWED: 0,
            ADHERENCE_NOT_EXECUTED: 0,
            ADHERENCE_OUTCOME_PENDING: 0,
            ADHERENCE_NOT_APPLICABLE: 0,
        }
        linked_order_ids: List[int] = []

        for entry in entries:
            approval = self._brief_approval_repository.get_by_brief_id(entry.brief_id)
            approved_paper = approval is not None
            order_id = approval.order_id if approval is not None else None
            trade_id = approval.trade_id if approval is not None else None

            if approved_paper:
                linked_order_ids.append(order_id)  # type: ignore[arg-type]

            adherence = self._resolve_adherence(entry, approved_paper)
            adherence_summary[adherence] += 1

            traces.append(
                DecisionTrace(
                    entry_id=entry.entry_id,
                    brief_id=entry.brief_id,
                    symbol=entry.symbol,
                    decision=entry.decision,
                    decided_at=entry.decided_at,
                    risk_policy_status=entry.risk_policy_status,
                    outcome_status=entry.outcome_status,
                    approved_paper=approved_paper,
                    order_id=order_id,
                    trade_id=trade_id,
                    adherence=adherence,
                )
            )

        approved_paper_count = sum(1 for t in traces if t.approved_paper)
        linked_trade_count = self._count_linked_trades(linked_order_ids)

        return PaperReviewResult(
            account_id=account_id,
            generated_at=datetime.now(timezone.utc).isoformat(),
            period_since=since,
            period_until=until,
            total_reviewed_decisions=len(entries),
            take_count=take_count,
            skip_count=skip_count,
            wait_count=wait_count,
            approved_paper_count=approved_paper_count,
            linked_order_count=len(set(linked_order_ids)),
            linked_trade_count=linked_trade_count,
            decision_traces=tuple(traces),
            strategy_breakdown=self._strategy_breakdown(account_id),
            market_regime_breakdown=self._market_regime_breakdown(account_id),
            adherence_summary=adherence_summary,
            valuation_freshness=self._valuation_freshness(account_id, since, until),
        )

    def _reviewed_entries(
        self, since: Optional[str], until: Optional[str]
    ) -> List[JournalEntry]:
        """Return the journal entries decided in ``[since, until)``, ordered by id."""
        entries = sorted(self._journal_repository.list_all(), key=lambda e: e.entry_id)
        if since is not None:
            entries = [e for e in entries if e.decided_at >= since]
        if until is not None:
            entries = [e for e in entries if e.decided_at < until]
        return entries

    @staticmethod
    def _resolve_adherence(entry: JournalEntry, approved_paper: bool) -> str:
        if entry.decision != DECISION_TAKE or entry.risk_policy_status != _RISK_POLICY_ACCEPTED:
            return ADHERENCE_NOT_APPLICABLE
        if not approved_paper:
            return ADHERENCE_NOT_EXECUTED
        if entry.outcome_status is None:
            return ADHERENCE_OUTCOME_PENDING
        return ADHERENCE_FOLLOWED

    def _count_linked_trades(self, linked_order_ids: List[int]) -> int:
        total = 0
        for order_id in set(linked_order_ids):
            total += len(self._trade_repository.list_by_order(order_id))
        return total

    def _strategy_breakdown(
        self, account_id: str
    ) -> Union[Dict[str, StrategyPerformanceStatistics], str]:
        if self._strategy_performance_service is None:
            return NOT_AVAILABLE
        return self._strategy_performance_service.get_performance_by_strategy(account_id)

    def _market_regime_breakdown(
        self, account_id: str
    ) -> Union[Dict[str, MarketRegimePerformanceStatistics], str]:
        if self._market_regime_attribution_service is None:
            return NOT_AVAILABLE
        return self._market_regime_attribution_service.get_performance_by_regime(account_id)

    def _valuation_freshness(
        self, account_id: str, since: Optional[str], until: Optional[str]
    ) -> ValuationFreshnessCounts:
        if self._portfolio_snapshot_repository is None:
            return ValuationFreshnessCounts(status=NOT_AVAILABLE)

        snapshots = self._portfolio_snapshot_repository.list_by_account(account_id)
        if since is not None:
            snapshots = [s for s in snapshots if s.timestamp >= since]
        if until is not None:
            snapshots = [s for s in snapshots if s.timestamp < until]

        fresh = sum(1 for s in snapshots if s.valuation_status == _VALUATION_FRESH)
        stale = sum(1 for s in snapshots if s.valuation_status == _VALUATION_STALE)
        unavailable = sum(1 for s in snapshots if s.valuation_status is None)

        return ValuationFreshnessCounts(
            status="AVAILABLE",
            fresh=fresh,
            stale=stale,
            unavailable=unavailable,
        )