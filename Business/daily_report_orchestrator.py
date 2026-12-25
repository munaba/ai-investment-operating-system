"""DailyReportOrchestrator: scan, performance summary, one notification, in that order.

It has no timer. A command or a scheduled job calls it.
"""

from __future__ import annotations

from Business.manual_scan_service import ManualScanService
from Business.notification_builder import NotificationBuilder
from Business.notification_event import NotificationEvent
from Business.notification_manager import NotificationManager
from Business.performance_summary_production_service import (
    PerformanceSummaryProductionService,
)


class DailyReportOrchestrator:
    """Runs the daily report. Any failure, also of the notification, reaches the caller."""

    def __init__(
        self,
        manual_scan_service: ManualScanService,
        performance_summary_production_service: PerformanceSummaryProductionService,
        notification_builder: NotificationBuilder,
        notification_manager: NotificationManager,
    ) -> None:
        self._manual_scan_service = manual_scan_service
        self._performance_summary_production_service = (
            performance_summary_production_service
        )
        self._notification_builder = notification_builder
        self._notification_manager = notification_manager

    def run_daily_report(self, account_id: str, generated_at: str) -> NotificationEvent:
        """Run a scan, send the daily report and return the event that was sent.

        Args:
            generated_at: timestamp of the scan and of the notification.
        """
        report = self._manual_scan_service.run_scan(generated_at)
        performance = self._performance_summary_production_service.get_performance_summary(
            account_id
        )
        event = self._notification_builder.build_daily_report(report, performance)
        self._notification_manager.notify(event)
        return event