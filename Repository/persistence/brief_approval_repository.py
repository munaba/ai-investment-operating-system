from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from Database.models import BriefApproval
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class BriefApprovalRepository(BasePersistenceRepository):
    """Links a decision brief to the paper order and trade that came from it, at most one link per
    brief (primary key). ``PaperReviewService`` reads the links. Nothing in the program writes new
    ones at the moment."""

    def create(
        self,
        brief_id: int,
        order_id: int,
        trade_id: int,
        approved_at: str,
    ) -> BriefApproval:
        """``approved_at`` is the ISO-8601 time of the human approval. Raises ``RepositoryError``
        when the brief already has a link or one of the ids does not exist."""
        now = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            INSERT INTO brief_approvals
                (brief_id, order_id, trade_id, approved_at, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (brief_id, order_id, trade_id, approved_at, now),
        )
        return BriefApproval(
            brief_id=brief_id,
            order_id=order_id,
            trade_id=trade_id,
            approved_at=approved_at,
            recorded_at=now,
        )

    def get_by_brief_id(self, brief_id: int) -> Optional[BriefApproval]:
        result = self._execute(
            "SELECT * FROM brief_approvals WHERE brief_id = ?",
            (brief_id,),
        )
        return self._row_to_approval(result.rows[0]) if result.rows else None

    def get_by_order_id(self, order_id: int) -> Optional[BriefApproval]:
        result = self._execute(
            "SELECT * FROM brief_approvals WHERE order_id = ?",
            (order_id,),
        )
        return self._row_to_approval(result.rows[0]) if result.rows else None

    def list_all(self) -> List[BriefApproval]:
        result = self._execute("SELECT * FROM brief_approvals ORDER BY brief_id ASC")
        return [self._row_to_approval(row) for row in result.rows]

    @staticmethod
    def _row_to_approval(row) -> BriefApproval:
        return BriefApproval(
            brief_id=row["brief_id"],
            order_id=row["order_id"],
            trade_id=row["trade_id"],
            approved_at=row["approved_at"],
            recorded_at=row["recorded_at"],
        )