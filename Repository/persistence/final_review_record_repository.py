"""The final review of an observation window, one row per window (unique index).

``SustainedUseFinalReviewService`` checks the values. The evidence and the human decision have
separate updates, so new evidence never changes a decision.
"""

from __future__ import annotations

from typing import List, Optional

from Database.models import FinalReviewRecord
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

#: Every review starts here. Only ``record_decision`` changes it.
DECISION_PENDING: str = "PENDING"


class FinalReviewRecordRepository(BasePersistenceRepository):
    def get_by_window(self, observation_window_id: int) -> Optional[FinalReviewRecord]:
        result = self._execute(
            "SELECT * FROM final_review_records WHERE observation_window_id = ?",
            (observation_window_id,),
        )
        return self._row_to_record(result.rows[0]) if result.rows else None

    def get_by_id(self, review_id: int) -> Optional[FinalReviewRecord]:
        result = self._execute(
            "SELECT * FROM final_review_records WHERE review_id = ?",
            (review_id,),
        )
        return self._row_to_record(result.rows[0]) if result.rows else None

    def create(
        self,
        *,
        observation_window_id: int,
        reviewed_at: str,
        evidence_status: str,
        known_limitations: str,
        operator_feedback_ids: str,
        created_at: str,
    ) -> FinalReviewRecord:
        """``known_limitations`` and ``operator_feedback_ids`` are JSON lists, the times are
        ISO-8601 UTC. Raises ``RepositoryError`` when the window already has a review."""
        result = self._execute(
            """
            INSERT INTO final_review_records
                (observation_window_id, reviewed_at, evidence_status,
                 known_limitations, operator_feedback_ids, human_decision,
                 decision_note, decided_at, decided_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
            """,
            (
                observation_window_id,
                reviewed_at,
                evidence_status,
                known_limitations,
                operator_feedback_ids,
                DECISION_PENDING,
                created_at,
                created_at,
            ),
        )
        review_id = result.lastrowid
        return FinalReviewRecord(
            review_id=review_id,
            observation_window_id=observation_window_id,
            reviewed_at=reviewed_at,
            evidence_status=evidence_status,
            known_limitations=known_limitations,
            operator_feedback_ids=operator_feedback_ids,
            human_decision=DECISION_PENDING,
            decision_note=None,
            decided_at=None,
            decided_by=None,
            created_at=created_at,
            updated_at=created_at,
        )

    def update_evidence(
        self,
        observation_window_id: int,
        *,
        reviewed_at: str,
        evidence_status: str,
        known_limitations: str,
        operator_feedback_ids: str,
        updated_at: str,
    ) -> Optional[FinalReviewRecord]:
        """Replace the evidence and keep the decision. ``None`` when the window has no review."""
        existing = self.get_by_window(observation_window_id)
        if existing is None:
            return None
        self._execute(
            """
            UPDATE final_review_records
            SET reviewed_at = ?, evidence_status = ?, known_limitations = ?,
                operator_feedback_ids = ?, updated_at = ?
            WHERE observation_window_id = ?
            """,
            (
                reviewed_at,
                evidence_status,
                known_limitations,
                operator_feedback_ids,
                updated_at,
                observation_window_id,
            ),
        )
        return self.get_by_window(observation_window_id)

    def record_decision(
        self,
        observation_window_id: int,
        *,
        human_decision: str,
        decision_note: Optional[str],
        decided_at: str,
        decided_by: Optional[str],
        updated_at: str,
    ) -> Optional[FinalReviewRecord]:
        """Store the decision and keep the evidence. ``None`` when the window has no review."""
        existing = self.get_by_window(observation_window_id)
        if existing is None:
            return None
        self._execute(
            """
            UPDATE final_review_records
            SET human_decision = ?, decision_note = ?, decided_at = ?,
                decided_by = ?, updated_at = ?
            WHERE observation_window_id = ?
            """,
            (
                human_decision,
                decision_note,
                decided_at,
                decided_by,
                updated_at,
                observation_window_id,
            ),
        )
        return self.get_by_window(observation_window_id)

    def list_all(self) -> List[FinalReviewRecord]:
        result = self._execute("SELECT * FROM final_review_records ORDER BY review_id ASC")
        return [self._row_to_record(row) for row in result.rows]

    @staticmethod
    def _row_to_record(row) -> FinalReviewRecord:
        return FinalReviewRecord(
            review_id=row["review_id"],
            observation_window_id=row["observation_window_id"],
            reviewed_at=row["reviewed_at"],
            evidence_status=row["evidence_status"],
            known_limitations=row["known_limitations"],
            operator_feedback_ids=row["operator_feedback_ids"],
            human_decision=row["human_decision"],
            decision_note=row["decision_note"],
            decided_at=row["decided_at"],
            decided_by=row["decided_by"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )