from __future__ import annotations

from typing import List, Optional

from Database.models import RiskLimits
from Repository.persistence.base_persistence_repository import BasePersistenceRepository

#: The limits belong to the person, not to a symbol or an account, so there is only one row.
_DEFAULT_ROW_ID = "default"


class RiskLimitsRepository(BasePersistenceRepository):
    """The personal risk limits, in one row. ``RiskLedgerPolicy`` applies them."""

    def save(
        self,
        *,
        reference_capital: float,
        max_risk_per_trade_percent: float,
        max_daily_loss: float,
        max_trades_per_day: int,
        loss_streak_cooldown: int,
        updated_at: str,
        allowed_symbols: Optional[List[str]] = None,
    ) -> RiskLimits:
        """Create or overwrite the row.

        Args:
            reference_capital: Fixed amount that the percentage is taken from, not the live equity.
            max_risk_per_trade_percent: ``2`` means 2%.
            max_daily_loss: Realized loss per day, in money. A day is a UTC day.
            max_trades_per_day: Accepted ``TAKE`` decisions per UTC day.
            loss_streak_cooldown: Losses in a row that block further ``TAKE`` decisions. 0 turns it
                off.
            allowed_symbols: ``None`` or empty allows every symbol.
        """
        allowed_symbols_text = ",".join(s.upper() for s in allowed_symbols) if allowed_symbols else None

        if self.get_current() is None:
            self._execute(
                """
                INSERT INTO risk_limits
                    (id, reference_capital, max_risk_per_trade_percent, max_daily_loss,
                     max_trades_per_day, loss_streak_cooldown, allowed_symbols, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _DEFAULT_ROW_ID,
                    reference_capital,
                    max_risk_per_trade_percent,
                    max_daily_loss,
                    max_trades_per_day,
                    loss_streak_cooldown,
                    allowed_symbols_text,
                    updated_at,
                ),
            )
        else:
            self._execute(
                """
                UPDATE risk_limits
                SET reference_capital = ?,
                    max_risk_per_trade_percent = ?,
                    max_daily_loss = ?,
                    max_trades_per_day = ?,
                    loss_streak_cooldown = ?,
                    allowed_symbols = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    reference_capital,
                    max_risk_per_trade_percent,
                    max_daily_loss,
                    max_trades_per_day,
                    loss_streak_cooldown,
                    allowed_symbols_text,
                    updated_at,
                    _DEFAULT_ROW_ID,
                ),
            )
        return RiskLimits(
            id=_DEFAULT_ROW_ID,
            reference_capital=reference_capital,
            max_risk_per_trade_percent=max_risk_per_trade_percent,
            max_daily_loss=max_daily_loss,
            max_trades_per_day=max_trades_per_day,
            loss_streak_cooldown=loss_streak_cooldown,
            allowed_symbols=[s.upper() for s in allowed_symbols] if allowed_symbols else None,
            updated_at=updated_at,
        )

    def get_current(self) -> Optional[RiskLimits]:
        """``None`` until limits are saved. Every ``TAKE`` is rejected until then."""
        result = self._execute(
            "SELECT * FROM risk_limits WHERE id = ?",
            (_DEFAULT_ROW_ID,),
        )
        return self._row_to_limits(result.rows[0]) if result.rows else None

    @staticmethod
    def _row_to_limits(row) -> RiskLimits:
        allowed_symbols_text = row["allowed_symbols"]
        allowed_symbols = allowed_symbols_text.split(",") if allowed_symbols_text else None
        return RiskLimits(
            id=row["id"],
            reference_capital=row["reference_capital"],
            max_risk_per_trade_percent=row["max_risk_per_trade_percent"],
            max_daily_loss=row["max_daily_loss"],
            max_trades_per_day=row["max_trades_per_day"],
            loss_streak_cooldown=row["loss_streak_cooldown"],
            allowed_symbols=allowed_symbols,
            updated_at=row["updated_at"],
        )