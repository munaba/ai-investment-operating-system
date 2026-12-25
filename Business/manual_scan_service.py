"""ManualScanService: scans the watchlist, ranks the result and stores one snapshot per symbol.

A symbol that could not be ranked is stored too, with status ``error`` and the reason, so a
failed analysis stays visible.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Dict, Optional

from Business.ranking_engine import RankingEngine
from Business.recommendation_service import RecommendationService
from Business.report_service import Report, ReportService
from Orchestration.watchlist_scanner import WatchlistScanner
from Repository.persistence.snapshot_repository import SnapshotRepository


class ManualScanService:
    """Runs the scan from the watchlist to the stored snapshots. Errors reach the caller."""

    def __init__(
        self,
        watchlist_scanner: WatchlistScanner,
        ranking_engine: RankingEngine,
        recommendation_service: RecommendationService,
        report_service: ReportService,
        snapshot_repository: SnapshotRepository,
    ) -> None:
        self._watchlist_scanner = watchlist_scanner
        self._ranking_engine = ranking_engine
        self._recommendation_service = recommendation_service
        self._report_service = report_service
        self._snapshot_repository = snapshot_repository

    def run_scan(self, generated_at: str) -> Report:
        """Scan, rank, store and return the report.

        Args:
            generated_at: timestamp of the report and ``scan_time`` of every stored snapshot.
        """
        scan_result = self._watchlist_scanner.scan()
        ranked_symbols = self._ranking_engine.rank(scan_result)
        recommendations = self._recommendation_service.build_recommendations(ranked_symbols)
        report = self._report_service.build_report(recommendations, generated_at)

        # ``Recommendation`` does not carry the score, so take it from the ranked symbol.
        ranked_by_symbol = {ranked.symbol: ranked for ranked in ranked_symbols}

        for recommendation in report.recommendations:
            ranked = ranked_by_symbol.get(recommendation.symbol)
            self._snapshot_repository.create(
                scan_time=generated_at,
                symbol=recommendation.symbol,
                recommendation=recommendation.recommendation,
                confidence=recommendation.confidence,
                priority=recommendation.priority,
                rank=recommendation.rank,
                status="success",
                score=ranked.score if ranked is not None else None,
                score_breakdown_json=self._breakdown_json(ranked),
                evidence_summary=self._evidence_summary(scan_result, recommendation.symbol),
            )

        # ``rank()`` drops failed symbols without a message. Store them with the reason.
        for symbol, reason in self._ranking_engine.extract_failures(scan_result):
            self._snapshot_repository.create(
                scan_time=generated_at,
                symbol=symbol,
                status="error",
                error_message=reason,
                evidence_summary=self._evidence_summary(scan_result, symbol),
            )

        return report

    @staticmethod
    def _breakdown_json(ranked_symbol) -> Optional[str]:
        """The score breakdown as JSON, or ``None`` when there is none."""
        if ranked_symbol is None or ranked_symbol.score_breakdown is None:
            return None
        return json.dumps(asdict(ranked_symbol.score_breakdown))

    @staticmethod
    def _evidence_summary(scan_result: Dict[str, Any], symbol: str) -> Optional[str]:
        """The summary text of the watchlist analysis, or ``None`` when it is missing or
        malformed.
        """
        agent_result = scan_result.get(symbol)
        if not isinstance(agent_result, dict):
            return None
        watchlist_result = agent_result.get("watchlist")
        if watchlist_result is None or watchlist_result.success is not True:
            return None
        output = watchlist_result.output
        if not isinstance(output, dict):
            return None
        watchlist_list = output.get("watchlist")
        if not isinstance(watchlist_list, list) or not watchlist_list:
            return None
        entry = watchlist_list[0]
        if not isinstance(entry, dict):
            return None
        summary = entry.get("summary")
        return summary if isinstance(summary, str) else None