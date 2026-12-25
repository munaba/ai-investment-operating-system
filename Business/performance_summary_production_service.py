"""PerformanceSummaryProductionService: the performance summary of one account.

It loads trades, positions and the stored equity curve and hands them to
``PerformanceSummaryService``.
"""

from __future__ import annotations

from typing import Optional

from Business.performance_summary_service import (
    PerformanceSummary,
    PerformanceSummaryService,
)
from Business.portfolio_snapshot_service import PortfolioSnapshotService
from Core.exceptions import ValidationError
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.position_repository import PositionRepository
from Repository.persistence.trade_repository import TradeRepository


class PerformanceSummaryProductionService:
    """Reads one account and never writes."""

    def __init__(
        self,
        account_repository: AccountRepository,
        trade_repository: TradeRepository,
        position_repository: PositionRepository,
        portfolio_snapshot_service: PortfolioSnapshotService,
        performance_summary_service: PerformanceSummaryService,
    ) -> None:
        self._account_repository = account_repository
        self._trade_repository = trade_repository
        self._position_repository = position_repository
        self._portfolio_snapshot_service = portfolio_snapshot_service
        self._performance_summary_service = performance_summary_service

    def get_performance_summary(
        self,
        account_id: str,
        *,
        start_timestamp: Optional[str] = None,
        end_timestamp: Optional[str] = None,
    ) -> PerformanceSummary:
        """Build the summary of ``account_id``.

        Args:
            start_timestamp: inclusive ISO-8601 bound for the equity curve only. Trades and
                positions are never filtered by time.
            end_timestamp: the same for the end.

        Raises:
            ValidationError: unknown account.
        """
        account = self._account_repository.get_by_id(account_id)
        if account is None:
            raise ValidationError(
                f"Cannot build performance summary: account {account_id} not found",
                details={"account_id": account_id},
            )

        trades = self._trade_repository.list_by_account(account_id)
        positions = self._position_repository.list_by_account(account_id)

        equity_curve_points = self._portfolio_snapshot_service.get_equity_curve(
            account_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
        )
        equity_curve = [point.equity for point in equity_curve_points]

        return self._performance_summary_service.build(
            trades=trades,
            positions=positions,
            equity_curve=equity_curve,
        )