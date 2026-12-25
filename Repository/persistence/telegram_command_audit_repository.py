"""Append-only log of the text messages the bot received and what came of them, including the
rejected ones."""

from __future__ import annotations

from typing import List, Optional

from Core.redaction import redact_secrets
from Database.models import TelegramCommandAudit
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

#: Values of ``status``. ``TelegramInboundControlPlane`` chooses one; nothing checks it here.
EXECUTED: str = "EXECUTED"
EXECUTED_REPLY_FAILED: str = "EXECUTED_REPLY_FAILED"
REJECTED_UNAUTHORIZED: str = "REJECTED_UNAUTHORIZED"
UNKNOWN_COMMAND: str = "UNKNOWN_COMMAND"
ERROR: str = "ERROR"


class TelegramCommandAuditRepository(BasePersistenceRepository):
    def record(
        self,
        command: str,
        *,
        status: str,
        received_at: str,
        update_id: Optional[int] = None,
        chat_id: Optional[str] = None,
        raw_text: Optional[str] = None,
        detail: Optional[str] = None,
    ) -> TelegramCommandAudit:
        """``command`` is the first word of the message, such as ``/scan``."""
        detail = redact_secrets(detail) if detail is not None else None  # handler errors may quote URLs
        result = self._execute(
            """
            INSERT INTO telegram_command_audit
                (update_id, chat_id, command, raw_text, status, detail, received_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (update_id, chat_id, command, raw_text, status, detail, received_at),
        )
        return TelegramCommandAudit(
            id=result.lastrowid,
            update_id=update_id,
            chat_id=chat_id,
            command=command,
            raw_text=raw_text,
            status=status,
            detail=detail,
            received_at=received_at,
        )

    def list_recent(self, limit: int = 50) -> List[TelegramCommandAudit]:
        """Newest first."""
        result = self._execute(
            "SELECT * FROM telegram_command_audit ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [self._row_to_audit(row) for row in result.rows]

    def list_by_chat(self, chat_id: str, limit: int = 50) -> List[TelegramCommandAudit]:
        """Newest first."""
        result = self._execute(
            """
            SELECT * FROM telegram_command_audit
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        return [self._row_to_audit(row) for row in result.rows]

    def list_all(self) -> List[TelegramCommandAudit]:
        result = self._execute("SELECT * FROM telegram_command_audit ORDER BY id ASC")
        return [self._row_to_audit(row) for row in result.rows]

    @staticmethod
    def _row_to_audit(row) -> TelegramCommandAudit:
        return TelegramCommandAudit(
            id=row["id"],
            update_id=row["update_id"],
            chat_id=row["chat_id"],
            command=row["command"],
            raw_text=row["raw_text"],
            status=row["status"],
            detail=row["detail"],
            received_at=row["received_at"],
        )