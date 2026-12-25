"""The notification event: its types and its fields."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict


class NotificationEventType(Enum):
    NEW_SIGNAL = "NEW_SIGNAL"
    ORDER_EXECUTED = "ORDER_EXECUTED"
    STOP_LOSS_TRIGGERED = "STOP_LOSS_TRIGGERED"
    RISK_LIMIT_EXCEEDED = "RISK_LIMIT_EXCEEDED"
    DAILY_REPORT = "DAILY_REPORT"
    DATA_FETCH_FAILED = "DATA_FETCH_FAILED"
    SCAN_FAILED = "SCAN_FAILED"


@dataclass(frozen=True)
class NotificationEvent:
    """One notification. ``timestamp`` is when the event happened, as ISO-8601 text."""

    event_type: NotificationEventType
    timestamp: str
    title: str
    message: str
    metadata: Dict[str, Any] = field(default_factory=dict)