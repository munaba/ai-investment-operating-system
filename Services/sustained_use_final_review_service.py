"""SustainedUseFinalReviewService: operator feedback and the human decision per window.

One ``FinalReviewRecord`` per observation window holds the evidence status, the
feedback ids and the decision. The code never proposes a decision: it stays PENDING
until a caller supplies one. A decision other than PENDING is refused while the
window has no scheduler runs, because there is nothing to review yet.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional, Sequence

from Core.exceptions import ValidationError
from Database.models import (
    FINAL_REVIEW_DECISION_AUTHORIZE_FUTURE_INVESTIGATION,
    FINAL_REVIEW_DECISION_CONTINUE,
    FINAL_REVIEW_DECISION_PENDING,
    FINAL_REVIEW_DECISION_SIMPLIFY,
    FinalReviewRecord,
    ObservationWindow,
    OperatorFeedback,
)
from Repository.persistence.final_review_record_repository import FinalReviewRecordRepository
from Repository.persistence.observation_window_repository import ObservationWindowRepository
from Repository.persistence.operator_feedback_repository import OperatorFeedbackRepository
from Services.sustained_use_review_service import (
    SustainedUseReviewResult,
    SustainedUseReviewService,
)

ALLOWED_DECISIONS = frozenset(
    {
        FINAL_REVIEW_DECISION_PENDING,
        FINAL_REVIEW_DECISION_CONTINUE,
        FINAL_REVIEW_DECISION_SIMPLIFY,
        FINAL_REVIEW_DECISION_AUTHORIZE_FUTURE_INVESTIGATION,
    }
)

#: These need evidence. PENDING does not, so a decision can always be undone.
_DECISIONS_REQUIRING_SUFFICIENT_EVIDENCE = frozenset(
    {
        FINAL_REVIEW_DECISION_CONTINUE,
        FINAL_REVIEW_DECISION_SIMPLIFY,
        FINAL_REVIEW_DECISION_AUTHORIZE_FUTURE_INVESTIGATION,
    }
)


def _known_limitations_to_json(result: SustainedUseReviewResult) -> str:
    """Return the limitations as a JSON list of strings."""
    return json.dumps(
        [
            f"[{limitation.status}] {limitation.dimension}: {limitation.detail}"
            for limitation in result.known_limitations
        ]
    )


class SustainedUseFinalReviewService:
    """Stores feedback, evidence and decisions for one observation window at a time.

    Every method uses the active window when ``window_id`` is omitted, and raises
    ``ValidationError`` when there is none or the id is unknown.
    """

    def __init__(
        self,
        observation_window_repository: ObservationWindowRepository,
        sustained_use_review_service: SustainedUseReviewService,
        operator_feedback_repository: OperatorFeedbackRepository,
        final_review_record_repository: FinalReviewRecordRepository,
    ) -> None:
        self._window_repository = observation_window_repository
        self._review_service = sustained_use_review_service
        self._feedback_repository = operator_feedback_repository
        self._record_repository = final_review_record_repository

    def _resolve_window(self, window_id: Optional[int]) -> ObservationWindow:
        if window_id is not None:
            window = self._window_repository.get_by_id(window_id)
            if window is None:
                raise ValidationError(
                    f"No observation window exists with window_id={window_id}.",
                    details={"window_id": window_id},
                )
            return window

        window = self._window_repository.get_active()
        if window is None:
            raise ValidationError(
                "No observation window is currently ACTIVE, and no window_id "
                "was supplied explicitly.",
                details={},
            )
        return window

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def load_final_review(self, *, window_id: Optional[int] = None) -> Optional[FinalReviewRecord]:
        """Return the stored record, or None when none exists. Writes nothing."""
        window = self._resolve_window(window_id)
        return self._record_repository.get_by_window(window.window_id)

    def refresh_review(
        self,
        *,
        window_id: Optional[int] = None,
        account_id: Optional[str] = None,
        starting_cash: Optional[float] = None,
    ) -> FinalReviewRecord:
        """Recompute the evidence and store it in the record of the window.

        Creates the record when there is none. An existing decision is not changed.
        Without ``account_id`` the account-level evidence is ``NOT_AVAILABLE``.
        ``starting_cash`` is passed to the reconciliation of cash and trades.
        """
        window = self._resolve_window(window_id)
        review_result = self._review_service.generate_review(
            window_id=window.window_id, account_id=account_id, starting_cash=starting_cash
        )
        return self._refresh_record(window, review_result)

    def _refresh_record(
        self, window: ObservationWindow, review_result: SustainedUseReviewResult
    ) -> FinalReviewRecord:
        feedback_rows = self._feedback_repository.list_by_window(window.window_id)
        feedback_ids_json = json.dumps([row.feedback_id for row in feedback_rows])
        limitations_json = _known_limitations_to_json(review_result)

        existing = self._record_repository.get_by_window(window.window_id)
        now = self._now()
        if existing is None:
            return self._record_repository.create(
                observation_window_id=window.window_id,
                reviewed_at=review_result.generated_at,
                evidence_status=review_result.overall_evidence_status,
                known_limitations=limitations_json,
                operator_feedback_ids=feedback_ids_json,
                created_at=now,
            )
        updated = self._record_repository.update_evidence(
            window.window_id,
            reviewed_at=review_result.generated_at,
            evidence_status=review_result.overall_evidence_status,
            known_limitations=limitations_json,
            operator_feedback_ids=feedback_ids_json,
            updated_at=now,
        )
        assert updated is not None  # existing was just read above
        return updated

    def record_feedback(
        self,
        *,
        window_id: Optional[int] = None,
        operator_rating: Optional[int] = None,
        alert_usefulness: Optional[str] = None,
        data_reliability_feedback: Optional[str] = None,
        decision_quality_feedback: Optional[str] = None,
        workflow_usability_feedback: Optional[str] = None,
        free_text: Optional[str] = None,
        concerns: Optional[Sequence[str]] = None,
        operator_label: Optional[str] = None,
        account_id: Optional[str] = None,
    ) -> OperatorFeedback:
        """Store one piece of feedback and link it to the record of the window.

        Every field is optional and stored as given. ``account_id`` is for the evidence of the
        record, as in ``refresh_review``.
        """
        window = self._resolve_window(window_id)
        feedback = self._feedback_repository.create(
            observation_window_id=window.window_id,
            recorded_at=self._now(),
            operator_rating=operator_rating,
            alert_usefulness=alert_usefulness,
            data_reliability_feedback=data_reliability_feedback,
            decision_quality_feedback=decision_quality_feedback,
            workflow_usability_feedback=workflow_usability_feedback,
            free_text=free_text,
            concerns=concerns,
            operator_label=operator_label,
        )

        # Refresh the record so it lists this feedback.
        review_result = self._review_service.generate_review(window_id=window.window_id, account_id=account_id)
        self._refresh_record(window, review_result)

        return feedback

    def list_feedback(self, *, window_id: Optional[int] = None) -> List[OperatorFeedback]:
        """Return all feedback of the window, oldest first."""
        window = self._resolve_window(window_id)
        return self._feedback_repository.list_by_window(window.window_id)

    def record_decision(
        self,
        *,
        human_decision: str,
        window_id: Optional[int] = None,
        decision_note: Optional[str] = None,
        decided_by: Optional[str] = None,
        account_id: Optional[str] = None,
        starting_cash: Optional[float] = None,
    ) -> FinalReviewRecord:
        """Refresh the evidence, then store the decision given by the user.

        Args:
            human_decision: PENDING, CONTINUE, SIMPLIFY or AUTHORIZE_FUTURE_INVESTIGATION.
                PENDING clears the note, the time and the name of an earlier decision.

        Raises:
            ValidationError: If the value is unknown, the window cannot be found, or a
                decision other than PENDING is given for a window without scheduler runs.
        """
        if human_decision not in ALLOWED_DECISIONS:
            raise ValidationError(
                f"Unknown human_decision {human_decision!r} -- expected one of "
                f"{sorted(ALLOWED_DECISIONS)}. This service never infers a decision; "
                "the caller must supply one of these exact values explicitly.",
                details={"human_decision": human_decision, "allowed": sorted(ALLOWED_DECISIONS)},
            )

        window = self._resolve_window(window_id)
        review_result = self._review_service.generate_review(
            window_id=window.window_id, account_id=account_id, starting_cash=starting_cash
        )

        if human_decision in _DECISIONS_REQUIRING_SUFFICIENT_EVIDENCE:
            if review_result.availability.scheduled_job_count == 0:
                raise ValidationError(
                    f"Cannot record human_decision={human_decision!r} for "
                    f"window_id={window.window_id}: this window's real evidence is "
                    "insufficient for a final decision (availability.scheduled_job_count "
                    "== 0 -- no scheduler job runs have been recorded in this window "
                    "yet). Record human_decision='PENDING' instead, or wait until real "
                    "operating records accrue.",
                    details={
                        "window_id": window.window_id,
                        "human_decision": human_decision,
                        "scheduled_job_count": review_result.availability.scheduled_job_count,
                    },
                )

        # The row must exist, with current evidence, before the decision is written.
        self._refresh_record(window, review_result)

        now = self._now()
        if human_decision == FINAL_REVIEW_DECISION_PENDING:
            decided_at_value: Optional[str] = None
            decided_by_value: Optional[str] = None
            decision_note_value: Optional[str] = None
        else:
            decided_at_value = now
            decided_by_value = decided_by
            decision_note_value = decision_note

        updated = self._record_repository.record_decision(
            window.window_id,
            human_decision=human_decision,
            decision_note=decision_note_value,
            decided_at=decided_at_value,
            decided_by=decided_by_value,
            updated_at=now,
        )
        assert updated is not None  # _refresh_record just guaranteed the row exists
        return updated