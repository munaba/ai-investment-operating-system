from __future__ import annotations

from typing import List, Optional

from Database.models import RankingSnapshot
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class SnapshotRepository(BasePersistenceRepository):
    """Scan results, one row per symbol and ``scan_time`` (unique index). A row never changes."""

    def create(
        self,
        scan_time: str,
        symbol: str,
        recommendation: Optional[str] = None,
        confidence: Optional[str] = None,
        priority: Optional[int] = None,
        rank: Optional[int] = None,
        *,
        status: str = "success",
        score: Optional[int] = None,
        score_breakdown_json: Optional[str] = None,
        evidence_summary: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> RankingSnapshot:
        """Store one result. When the symbol already has a row for this ``scan_time``, that row is
        returned and nothing is written.

        Args:
            scan_time: ISO-8601 time of the scan, the same for all its symbols.
            status: ``success``, or ``error`` for a symbol that could not be ranked. An error row
                has an ``error_message`` and no recommendation, score or rank.
            score_breakdown_json: The ``ScoreBreakdown`` behind ``score``.
        """
        try:
            result = self._execute(
                """
                INSERT INTO ranking_snapshots
                    (scan_time, symbol, status, recommendation, confidence,
                     priority, rank, score, score_breakdown_json,
                     evidence_summary, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(scan_time, symbol) DO NOTHING
                """,
                (
                    scan_time,
                    symbol,
                    status,
                    recommendation,
                    confidence,
                    priority,
                    rank,
                    score,
                    score_breakdown_json,
                    evidence_summary,
                    error_message,
                ),
            )
        except Exception as exc:
            err = str(exc)
            if "ON CONFLICT clause does not match" in err or "ON CONFLICT clause does not match" in err:
                from Core.exceptions import RepositoryError
                raise RepositoryError(
                    "SnapshotRepository.create() failed: the unique index "
                    "ux_ranking_snapshots_scan_time_symbol is missing. "
                    "Run `python main.py init` before using "
                    "create()."
                ) from exc
            raise
        if result.rowcount == 0:
            existing = self._execute(
                "SELECT * FROM ranking_snapshots WHERE scan_time = ? AND symbol = ?",
                (scan_time, symbol),
            ).rows
            if existing:
                return self._row_to_snapshot(existing[0])
        return RankingSnapshot(
            snapshot_id=result.lastrowid,
            scan_time=scan_time,
            symbol=symbol,
            recommendation=recommendation,
            confidence=confidence,
            priority=priority,
            rank=rank,
            status=status,
            score=score,
            score_breakdown_json=score_breakdown_json,
            evidence_summary=evidence_summary,
            error_message=error_message,
        )

    def get_by_id(self, snapshot_id: int) -> Optional[RankingSnapshot]:
        result = self._execute(
            "SELECT * FROM ranking_snapshots WHERE snapshot_id = ?",
            (snapshot_id,),
        )
        return self._row_to_snapshot(result.rows[0]) if result.rows else None

    def list_latest(self) -> List[RankingSnapshot]:
        """The newest scan, by rank. Error rows have no rank and come first."""
        result = self._execute(
            """
            SELECT * FROM ranking_snapshots
            WHERE scan_time = (SELECT MAX(scan_time) FROM ranking_snapshots)
            ORDER BY rank ASC
            """
        )
        return [self._row_to_snapshot(row) for row in result.rows]

    def list_by_scan_time(self, scan_time: str) -> List[RankingSnapshot]:
        """Sorted like ``list_latest``."""
        result = self._execute(
            "SELECT * FROM ranking_snapshots WHERE scan_time = ? ORDER BY rank ASC",
            (scan_time,),
        )
        return [self._row_to_snapshot(row) for row in result.rows]

    def list_all(self) -> List[RankingSnapshot]:
        result = self._execute("SELECT * FROM ranking_snapshots ORDER BY snapshot_id ASC")
        return [self._row_to_snapshot(row) for row in result.rows]

    def list_errors_by_scan_time(self, scan_time: str) -> List[RankingSnapshot]:
        result = self._execute(
            "SELECT * FROM ranking_snapshots WHERE scan_time = ? AND status = 'error' "
            "ORDER BY snapshot_id ASC",
            (scan_time,),
        )
        return [self._row_to_snapshot(row) for row in result.rows]

    @staticmethod
    def _row_to_snapshot(row) -> RankingSnapshot:
        keys = row.keys() if hasattr(row, "keys") else {}
        return RankingSnapshot(
            snapshot_id=row["snapshot_id"],
            scan_time=row["scan_time"],
            symbol=row["symbol"],
            recommendation=row["recommendation"],
            confidence=row["confidence"],
            priority=row["priority"],
            rank=row["rank"],
            status=row["status"] if "status" in keys else "success",
            score=row["score"] if "score" in keys else None,
            score_breakdown_json=row["score_breakdown_json"] if "score_breakdown_json" in keys else None,
            evidence_summary=row["evidence_summary"] if "evidence_summary" in keys else None,
            error_message=row["error_message"] if "error_message" in keys else None,
        )