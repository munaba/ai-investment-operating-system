"""NotificationBuilder: writes the text and the metadata of notifications. It sends nothing."""

from __future__ import annotations

from Business.notification_event import NotificationEvent, NotificationEventType
from Business.performance_summary_service import PerformanceSummary
from Business.report_service import Report
from Database.models import Trade


class NotificationBuilder:
    """Turns results into :class:`NotificationEvent` objects. Calculates nothing."""

    def __init__(self) -> None:
        pass

    def build_daily_report(
        self, report: Report, performance: PerformanceSummary
    ) -> NotificationEvent:
        """The daily report: time, number of symbols, win rate and maximum drawdown."""
        generated_at = report.generated_at
        total_symbols = report.total_symbols
        win_rate = performance.win_rate
        maximum_drawdown = performance.maximum_drawdown.maximum_drawdown

        message = (
            "Daily Report\n"
            "\n"
            "Generated:\n"
            f"{generated_at}\n"
            "\n"
            "Symbols:\n"
            f"{total_symbols}\n"
            "\n"
            "Win Rate:\n"
            f"{win_rate:.2%}\n"
            "\n"
            "Maximum Drawdown:\n"
            f"{maximum_drawdown:.2%}"
        )

        metadata = {
            "generated_at": generated_at,
            "total_symbols": total_symbols,
            "win_rate": win_rate,
            "maximum_drawdown": maximum_drawdown,
        }

        return NotificationEvent(
            event_type=NotificationEventType.DAILY_REPORT,
            timestamp=generated_at,
            title="Daily Report",
            message=message,
            metadata=metadata,
        )

    def build_order_executed(self, trade: Trade) -> NotificationEvent:
        """The message about one stored paper trade."""
        message = (
            "Order Executed\n"
            "\n"
            "Symbol:\n"
            f"{trade.symbol}\n"
            "\n"
            "Action:\n"
            f"{trade.action}\n"
            "\n"
            "Quantity:\n"
            f"{trade.quantity}\n"
            "\n"
            "Fill Price:\n"
            f"{trade.fill_price}\n"
            "\n"
            "Fee:\n"
            f"{trade.fee}\n"
            "\n"
            "Tax:\n"
            f"{trade.tax}\n"
            "\n"
            "Executed:\n"
            f"{trade.executed_at}"
        )

        metadata = {
            "trade_id": trade.trade_id,
            "order_id": trade.order_id,
            "account_id": trade.account_id,
            "symbol": trade.symbol,
            "action": trade.action,
            "quantity": trade.quantity,
            "fill_price": trade.fill_price,
            "fee": trade.fee,
            "tax": trade.tax,
            "executed_at": trade.executed_at,
        }

        return NotificationEvent(
            event_type=NotificationEventType.ORDER_EXECUTED,
            timestamp=trade.executed_at,
            title="Order Executed",
            message=message,
            metadata=metadata,
        )