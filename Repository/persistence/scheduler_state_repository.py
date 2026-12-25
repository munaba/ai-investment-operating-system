"""Scheduler job runs, one row per job and trading date. The health audit, the sustained-use review
and the dashboard read them. Nothing in the program writes new rows at the moment."""

from __future__ import annotations

from typing import List, Optional

from Core.redaction import redact_secrets
from Database.models import SchedulerJobRun
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

STATUS_RUNNING: str = "RUNNING"
STATUS_SUCCESS: str = "SUCCESS"
STATUS_FAILED: str = "FAILED"


class SchedulerStateRepository(BasePersistenceRepository):
    def get(self, job_type: str, trading_date: str) -> Optional[SchedulerJobRun]:
        result = self._execute(
            "SELECT * FROM scheduler_job_runs WHERE job_type = ? AND trading_date = ?",
            (job_type, trading_date),
        )
        return self._row_to_run(result.rows[0]) if result.rows else None

    def has_succeeded(self, job_type: str, trading_date: str) -> bool:
        row = self.get(job_type, trading_date)
        return row is not None and row.status == STATUS_SUCCESS

    def start(
        self,
        job_type: str,
        trading_date: str,
        *,
        started_at: str,
    ) -> SchedulerJobRun:
        """Begin an attempt: make the row, or reset it and add 1 to ``attempt``. ``trading_date`` is
        the IDX date (``YYYY-MM-DD``)."""
        existing = self.get(job_type, trading_date)
        if existing is None:
            self._execute(
                """
                INSERT INTO scheduler_job_runs
                    (job_type, trading_date, status, attempt, started_at,
                     finished_at, next_retry_at, detail)
                VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL)
                """,
                (job_type, trading_date, STATUS_RUNNING, 1, started_at),
            )
            attempt = 1
        else:
            attempt = existing.attempt + 1
            self._execute(
                """
                UPDATE scheduler_job_runs
                SET status = ?, attempt = ?, started_at = ?,
                    finished_at = NULL, next_retry_at = NULL, detail = NULL
                WHERE job_type = ? AND trading_date = ?
                """,
                (STATUS_RUNNING, attempt, started_at, job_type, trading_date),
            )
        return SchedulerJobRun(
            job_type=job_type,
            trading_date=trading_date,
            status=STATUS_RUNNING,
            attempt=attempt,
            started_at=started_at,
            finished_at=None,
            next_retry_at=None,
            detail=None,
        )

    def mark_success(
        self,
        job_type: str,
        trading_date: str,
        *,
        finished_at: str,
        detail: Optional[str] = None,
    ) -> Optional[SchedulerJobRun]:
        """Returns ``None`` when ``start`` was not called first."""
        if self.get(job_type, trading_date) is None:
            return None
        self._execute(
            """
            UPDATE scheduler_job_runs
            SET status = ?, finished_at = ?, next_retry_at = NULL, detail = ?
            WHERE job_type = ? AND trading_date = ?
            """,
            (STATUS_SUCCESS, finished_at, detail, job_type, trading_date),
        )
        return self.get(job_type, trading_date)

    def mark_failed(
        self,
        job_type: str,
        trading_date: str,
        *,
        finished_at: str,
        next_retry_at: Optional[str] = None,
        detail: Optional[str] = None,
    ) -> Optional[SchedulerJobRun]:
        """Returns ``None`` when ``start`` was not called first. ``next_retry_at`` is the earliest
        time for another attempt."""
        if self.get(job_type, trading_date) is None:
            return None
        detail = redact_secrets(detail) if detail is not None else None  # the dashboard publishes this text
        self._execute(
            """
            UPDATE scheduler_job_runs
            SET status = ?, finished_at = ?, next_retry_at = ?, detail = ?
            WHERE job_type = ? AND trading_date = ?
            """,
            (STATUS_FAILED, finished_at, next_retry_at, detail, job_type, trading_date),
        )
        return self.get(job_type, trading_date)

    def list_for_date(self, trading_date: str) -> List[SchedulerJobRun]:
        result = self._execute(
            "SELECT * FROM scheduler_job_runs WHERE trading_date = ? ORDER BY job_type ASC",
            (trading_date,),
        )
        return [self._row_to_run(row) for row in result.rows]

    def list_all(self) -> List[SchedulerJobRun]:
        result = self._execute(
            "SELECT * FROM scheduler_job_runs ORDER BY trading_date ASC, job_type ASC"
        )
        return [self._row_to_run(row) for row in result.rows]

    @staticmethod
    def _row_to_run(row) -> SchedulerJobRun:
        return SchedulerJobRun(
            job_type=row["job_type"],
            trading_date=row["trading_date"],
            status=row["status"],
            attempt=row["attempt"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            next_retry_at=row["next_retry_at"],
            detail=row["detail"],
        )