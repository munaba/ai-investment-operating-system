"""FailureRateEngine: the share of stored scans and finished orders that failed.

A scan fails when its snapshot has status ``error``. An order fails only when it is REJECTED:
CANCELLED and EXPIRED mean that somebody or the clock ended it. Orders refused by a pre-trade
gate are not counted, because they are never stored.
"""

from __future__ import annotations

from dataclasses import dataclass

from Repository.persistence.order_repository import OrderRepository
from Repository.persistence.snapshot_repository import SnapshotRepository

_SCAN_STATUS_ERROR = "error"

_ORDER_STATUS_REJECTED = "REJECTED"

#: Orders with a final outcome. Orders still in progress are not counted.
_ORDER_STATUSES_RESOLVED = frozenset(
    {"FILLED", "PARTIALLY_FILLED", "REJECTED", "CANCELLED", "EXPIRED"}
)


@dataclass
class FailureRateResult:
    """Failures, totals and ``failures / total`` for scans, for orders and for both together.

    A rate is ``0.0`` when its total is 0, so check the total before you read it as a result.
    """

    scan_total: int
    scan_failures: int
    scan_failure_rate: float
    order_total: int
    order_failures: int
    order_failure_rate: float
    combined_total: int
    combined_failures: int
    combined_failure_rate: float


class FailureRateEngine:
    """Reads all stored snapshots and orders. Reports the rates and does not judge them."""

    def __init__(
        self,
        snapshot_repository: SnapshotRepository,
        order_repository: OrderRepository,
    ) -> None:
        self._snapshot_repository = snapshot_repository
        self._order_repository = order_repository

    def calculate(self) -> FailureRateResult:
        """Compute the rates over all accounts and the full history."""
        snapshots = self._snapshot_repository.list_all()
        orders = self._order_repository.list_all()

        scan_total = len(snapshots)
        scan_failures = sum(
            1 for snapshot in snapshots if snapshot.status == _SCAN_STATUS_ERROR
        )
        scan_failure_rate = self._rate(scan_failures, scan_total)

        resolved_orders = [
            order for order in orders if order.status in _ORDER_STATUSES_RESOLVED
        ]
        order_total = len(resolved_orders)
        order_failures = sum(
            1 for order in resolved_orders if order.status == _ORDER_STATUS_REJECTED
        )
        order_failure_rate = self._rate(order_failures, order_total)

        combined_total = scan_total + order_total
        combined_failures = scan_failures + order_failures
        combined_failure_rate = self._rate(combined_failures, combined_total)

        return FailureRateResult(
            scan_total=scan_total,
            scan_failures=scan_failures,
            scan_failure_rate=scan_failure_rate,
            order_total=order_total,
            order_failures=order_failures,
            order_failure_rate=order_failure_rate,
            combined_total=combined_total,
            combined_failures=combined_failures,
            combined_failure_rate=combined_failure_rate,
        )

    @staticmethod
    def _rate(failures: int, total: int) -> float:
        if total == 0:
            return 0.0
        return failures / total