from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from Core.exceptions import ValidationError
from Database.models import Position
from Database.position_constants import POSITION_DIRECTIONS, POSITION_STATUSES
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class PositionRepository(BasePersistenceRepository):
    """Open and closed positions. ``PositionManager`` calculates every value; this class only checks
    that ``status`` and ``direction`` are known. Buying a symbol again after selling all of it makes
    a new row."""

    def create(
        self,
        account_id: str,
        symbol: str,
        quantity: float,
        average_price: float,
        realized_pnl: float,
        status: str,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        buy_fee_accumulated: float = 0.0,
        direction: str = "LONG",
    ) -> Position:
        """``buy_fee_accumulated`` is the buy fee of the shares still held. Raises
        ``ValidationError`` for an unknown status or direction and ``RepositoryError`` for an
        unknown account."""
        self._validate_status(status)
        self._validate_direction(direction)

        now = datetime.now(timezone.utc).isoformat()
        result = self._execute(
            """
            INSERT INTO positions
                (account_id, symbol, quantity, average_price, realized_pnl,
                 status, created_at, updated_at, stop_loss, take_profit,
                 buy_fee_accumulated, direction)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id, symbol, quantity, average_price, realized_pnl,
                status, now, now, stop_loss, take_profit, buy_fee_accumulated,
                direction,
            ),
        )
        return Position(
            position_id=result.lastrowid,
            account_id=account_id,
            symbol=symbol,
            quantity=quantity,
            average_price=average_price,
            realized_pnl=realized_pnl,
            status=status,
            created_at=now,
            updated_at=now,
            stop_loss=stop_loss,
            take_profit=take_profit,
            buy_fee_accumulated=buy_fee_accumulated,
            direction=direction,
        )

    def get_by_id(self, position_id: int) -> Optional[Position]:
        result = self._execute("SELECT * FROM positions WHERE position_id = ?", (position_id,))
        return self._row_to_position(result.rows[0]) if result.rows else None

    def get_open_position(self, account_id: str, symbol: str) -> Optional[Position]:
        result = self._execute(
            "SELECT * FROM positions WHERE account_id = ? AND symbol = ? AND status = 'open'",
            (account_id, symbol),
        )
        return self._row_to_position(result.rows[0]) if result.rows else None

    def list_by_account(self, account_id: str) -> List[Position]:
        result = self._execute(
            "SELECT * FROM positions WHERE account_id = ? ORDER BY position_id ASC",
            (account_id,),
        )
        return [self._row_to_position(row) for row in result.rows]

    def list_all(self) -> List[Position]:
        result = self._execute("SELECT * FROM positions ORDER BY position_id ASC")
        return [self._row_to_position(row) for row in result.rows]

    def update(
        self,
        position_id: int,
        quantity: float,
        average_price: float,
        realized_pnl: float,
        status: str,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        buy_fee_accumulated: float = 0.0,
        direction: str = "LONG",
    ) -> None:
        """Overwrite every value of the position. An unknown id is ignored without an error.

        An argument that is left out is written as its default, not kept: that erases a stop loss
        and turns a SHORT position into LONG. Read the row first and pass its values along.
        """
        self._validate_status(status)
        self._validate_direction(direction)

        updated_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            UPDATE positions
            SET quantity = ?, average_price = ?, realized_pnl = ?, status = ?,
                updated_at = ?, stop_loss = ?, take_profit = ?,
                buy_fee_accumulated = ?, direction = ?
            WHERE position_id = ?
            """,
            (
                quantity, average_price, realized_pnl, status, updated_at,
                stop_loss, take_profit, buy_fee_accumulated, direction,
                position_id,
            ),
        )

    @staticmethod
    def _validate_status(status: str) -> None:
        if status not in POSITION_STATUSES:
            raise ValidationError(
                f"Invalid status '{status}': must be one of {list(POSITION_STATUSES)}",
                details={"status": status},
            )

    @staticmethod
    def _validate_direction(direction: str) -> None:
        if direction not in POSITION_DIRECTIONS:
            raise ValidationError(
                f"Invalid direction '{direction}': must be one of {list(POSITION_DIRECTIONS)}",
                details={"direction": direction},
            )

    @staticmethod
    def _row_to_position(row) -> Position:
        return Position(
            position_id=row["position_id"],
            account_id=row["account_id"],
            symbol=row["symbol"],
            quantity=row["quantity"],
            average_price=row["average_price"],
            realized_pnl=row["realized_pnl"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            stop_loss=row["stop_loss"],
            take_profit=row["take_profit"],
            buy_fee_accumulated=row["buy_fee_accumulated"],
            direction=row["direction"],
        )