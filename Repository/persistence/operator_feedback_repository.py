"""Operator feedback about an observation window. Append-only, and a window can have several rows.
``SustainedUseFinalReviewService`` checks the window and the values."""

from __future__ import annotations

import json
from typing import List, Optional, Sequence

from Database.models import OperatorFeedback
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class OperatorFeedbackRepository(BasePersistenceRepository):
    def create(
        self,
        *,
        observation_window_id: int,
        recorded_at: str,
        operator_rating: Optional[int] = None,
        alert_usefulness: Optional[str] = None,
        data_reliability_feedback: Optional[str] = None,
        decision_quality_feedback: Optional[str] = None,
        workflow_usability_feedback: Optional[str] = None,
        free_text: Optional[str] = None,
        concerns: Optional[Sequence[str]] = None,
        operator_label: Optional[str] = None,
    ) -> OperatorFeedback:
        """``concerns`` is stored as a JSON list, ``[]`` when there are none."""
        concerns_json = json.dumps(list(concerns) if concerns else [])
        result = self._execute(
            """
            INSERT INTO operator_feedback
                (observation_window_id, recorded_at, operator_rating,
                 alert_usefulness, data_reliability_feedback,
                 decision_quality_feedback, workflow_usability_feedback,
                 free_text, concerns, operator_label)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation_window_id,
                recorded_at,
                operator_rating,
                alert_usefulness,
                data_reliability_feedback,
                decision_quality_feedback,
                workflow_usability_feedback,
                free_text,
                concerns_json,
                operator_label,
            ),
        )
        feedback_id = result.lastrowid
        return OperatorFeedback(
            feedback_id=feedback_id,
            observation_window_id=observation_window_id,
            recorded_at=recorded_at,
            operator_rating=operator_rating,
            alert_usefulness=alert_usefulness,
            data_reliability_feedback=data_reliability_feedback,
            decision_quality_feedback=decision_quality_feedback,
            workflow_usability_feedback=workflow_usability_feedback,
            free_text=free_text,
            concerns=concerns_json,
            operator_label=operator_label,
        )

    def get_by_id(self, feedback_id: int) -> Optional[OperatorFeedback]:
        result = self._execute(
            "SELECT * FROM operator_feedback WHERE feedback_id = ?",
            (feedback_id,),
        )
        return self._row_to_feedback(result.rows[0]) if result.rows else None

    def list_by_window(self, observation_window_id: int) -> List[OperatorFeedback]:
        result = self._execute(
            "SELECT * FROM operator_feedback WHERE observation_window_id = ? "
            "ORDER BY feedback_id ASC",
            (observation_window_id,),
        )
        return [self._row_to_feedback(row) for row in result.rows]

    def list_all(self) -> List[OperatorFeedback]:
        result = self._execute("SELECT * FROM operator_feedback ORDER BY feedback_id ASC")
        return [self._row_to_feedback(row) for row in result.rows]

    @staticmethod
    def _row_to_feedback(row) -> OperatorFeedback:
        return OperatorFeedback(
            feedback_id=row["feedback_id"],
            observation_window_id=row["observation_window_id"],
            recorded_at=row["recorded_at"],
            operator_rating=row["operator_rating"],
            alert_usefulness=row["alert_usefulness"],
            data_reliability_feedback=row["data_reliability_feedback"],
            decision_quality_feedback=row["decision_quality_feedback"],
            workflow_usability_feedback=row["workflow_usability_feedback"],
            free_text=row["free_text"],
            concerns=row["concerns"],
            operator_label=row["operator_label"],
        )