"""DecisionBriefPolicy: may the latest ranking snapshot of a symbol lead to a trade plan?

It only looks at the snapshot and its age. Prices, stop, target and position size come later, in
``DecisionBriefService``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from Database.models import RankingSnapshot

#: Maximum age of a scan. Older prices are no basis for an entry, stop or target of today.
#: ``JournalService`` uses the same limit for the age of a brief.
DEFAULT_STALE_AFTER = timedelta(hours=6)


@dataclass(frozen=True)
class DecisionBriefGateResult:
    """Outcome of :meth:`DecisionBriefPolicy.evaluate`.

    ``blocked_status`` is ``None`` when a plan may be tried, otherwise ``INSUFFICIENT_DATA``,
    ``DATA_ERROR``, ``DATA_STALE`` or ``NO_TRADE``. ``reason`` explains it.
    """

    blocked_status: Optional[str]
    reason: Optional[str]


class DecisionBriefPolicy:
    """The gate in front of a trade plan. Only a fresh BUY passes."""

    def evaluate(
        self,
        snapshot: Optional[RankingSnapshot],
        *,
        now: Optional[datetime] = None,
        stale_after: timedelta = DEFAULT_STALE_AFTER,
    ) -> DecisionBriefGateResult:
        """Check that ``snapshot`` exists, is not an error row, is fresh and says BUY.

        A pass does not mean the brief succeeds: pricing and the risk check can still fail.

        Args:
            snapshot: latest snapshot of the symbol, ``None`` if it was never scanned.
            now: timezone-aware, default the current UTC time.
        """
        if now is None:
            now = datetime.now(timezone.utc)

        if snapshot is None:
            return DecisionBriefGateResult(
                blocked_status="INSUFFICIENT_DATA",
                reason="No ranking snapshot exists for this symbol yet. Run a scan first.",
            )

        if snapshot.status == "error":
            return DecisionBriefGateResult(
                blocked_status="DATA_ERROR",
                reason=snapshot.error_message or "The most recent scan recorded an error for this symbol.",
            )

        scan_time = self._parse_timestamp(snapshot.scan_time)
        if scan_time is None:
            return DecisionBriefGateResult(
                blocked_status="DATA_ERROR",
                reason=f"Snapshot scan_time '{snapshot.scan_time}' could not be parsed.",
            )

        age = now - scan_time
        if age > stale_after:
            return DecisionBriefGateResult(
                blocked_status="DATA_STALE",
                reason=(
                    f"Most recent scan for this symbol is {age} old "
                    f"(stale after {stale_after}). Run a fresh scan first."
                ),
            )

        if not snapshot.recommendation or not snapshot.confidence:
            return DecisionBriefGateResult(
                blocked_status="INSUFFICIENT_DATA",
                reason="Snapshot is missing recommendation/confidence needed to brief this symbol.",
            )

        if snapshot.recommendation.upper() != "BUY":
            return DecisionBriefGateResult(
                blocked_status="NO_TRADE",
                reason=f"Latest recommendation is '{snapshot.recommendation}', not BUY -- nothing actionable to plan.",
            )

        return DecisionBriefGateResult(blocked_status=None, reason=None)

    @staticmethod
    def _parse_timestamp(value: str) -> Optional[datetime]:
        try:
            parsed = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed