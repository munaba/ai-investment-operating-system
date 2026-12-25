"""The last handled Telegram ``update_id``, so a restart neither repeats nor skips a message."""

from __future__ import annotations

from typing import List, Optional

from Database.models import TelegramInboundState
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

#: One bot needs one row. A second bot would need its own key.
DEFAULT_STATE_KEY: str = "default"


class TelegramInboundStateRepository(BasePersistenceRepository):
    def get(self, state_key: str = DEFAULT_STATE_KEY) -> Optional[TelegramInboundState]:
        result = self._execute(
            "SELECT * FROM telegram_inbound_state WHERE state_key = ?",
            (state_key,),
        )
        return self._row_to_state(result.rows[0]) if result.rows else None

    def get_last_update_id(self, state_key: str = DEFAULT_STATE_KEY) -> Optional[int]:
        """``None`` when the bot has never been polled."""
        row = self.get(state_key)
        return row.last_update_id if row is not None else None

    def set_last_update_id(
        self,
        last_update_id: int,
        *,
        updated_at: str,
        state_key: str = DEFAULT_STATE_KEY,
    ) -> TelegramInboundState:
        if self.get(state_key) is None:
            self._execute(
                """
                INSERT INTO telegram_inbound_state (state_key, last_update_id, updated_at)
                VALUES (?, ?, ?)
                """,
                (state_key, last_update_id, updated_at),
            )
        else:
            self._execute(
                """
                UPDATE telegram_inbound_state
                SET last_update_id = ?, updated_at = ?
                WHERE state_key = ?
                """,
                (last_update_id, updated_at, state_key),
            )
        return TelegramInboundState(
            state_key=state_key,
            last_update_id=last_update_id,
            updated_at=updated_at,
        )

    def list_all(self) -> List[TelegramInboundState]:
        result = self._execute(
            "SELECT * FROM telegram_inbound_state ORDER BY state_key ASC"
        )
        return [self._row_to_state(row) for row in result.rows]

    @staticmethod
    def _row_to_state(row) -> TelegramInboundState:
        return TelegramInboundState(
            state_key=row["state_key"],
            last_update_id=row["last_update_id"],
            updated_at=row["updated_at"],
        )