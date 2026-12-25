from __future__ import annotations

from typing import List, Optional

from Database.models import PortfolioSnapshot
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class PortfolioSnapshotRepository(BasePersistenceRepository):
    """The value of an account's portfolio at one moment, calculated by
    ``PortfolioSnapshotService``. A row never changes; a correction is a new row."""

    def create(
        self,
        account_id: str,
        cash: float,
        market_value: float,
        equity: float,
        realized_pnl: float,
        unrealized_pnl: float,
        drawdown: float,
        timestamp: str,
        *,
        exposure: Optional[float] = None,
        valuation_status: Optional[str] = None,
    ) -> PortfolioSnapshot:
        """Store one snapshot. Nothing is calculated or checked here.

        Args:
            equity: ``cash + market_value``.
            drawdown: Maximum drawdown of the equity curve up to and including this snapshot.
            timestamp: ISO-8601 UTC time of the valuation.
            exposure: ``None`` when unknown, which it always is today.
            valuation_status: ``FRESH``, ``STALE`` or ``None`` (not recorded). Dropped when the
                database does not have the column yet.
        """
        # The column does not exist before migration 29.
        has_valuation_status_column = self._has_valuation_status_column()

        if has_valuation_status_column:
            result = self._execute(
                """
                INSERT INTO portfolio_snapshots
                    (account_id, cash, market_value, equity, realized_pnl,
                     unrealized_pnl, exposure, drawdown, timestamp, valuation_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account_id,
                    cash,
                    market_value,
                    equity,
                    realized_pnl,
                    unrealized_pnl,
                    exposure,
                    drawdown,
                    timestamp,
                    valuation_status,
                ),
            )
        else:
            result = self._execute(
                """
                INSERT INTO portfolio_snapshots
                    (account_id, cash, market_value, equity, realized_pnl,
                     unrealized_pnl, exposure, drawdown, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account_id,
                    cash,
                    market_value,
                    equity,
                    realized_pnl,
                    unrealized_pnl,
                    exposure,
                    drawdown,
                    timestamp,
                ),
            )
            valuation_status = None
        return PortfolioSnapshot(
            snapshot_id=result.lastrowid,
            account_id=account_id,
            cash=cash,
            market_value=market_value,
            equity=equity,
            realized_pnl=realized_pnl,
            unrealized_pnl=unrealized_pnl,
            exposure=exposure,
            drawdown=drawdown,
            timestamp=timestamp,
            valuation_status=valuation_status,
        )

    def _has_valuation_status_column(self) -> bool:
        """Not cached, because the migration can run after this object was made."""
        result = self._execute("PRAGMA table_info(portfolio_snapshots)")
        return any(row.get("name") == "valuation_status" for row in result.rows)

    def get_by_id(self, snapshot_id: int) -> Optional[PortfolioSnapshot]:
        result = self._execute(
            "SELECT * FROM portfolio_snapshots WHERE snapshot_id = ?",
            (snapshot_id,),
        )
        return self._row_to_snapshot(result.rows[0]) if result.rows else None

    def list_by_account(self, account_id: str) -> List[PortfolioSnapshot]:
        """In the order the snapshots were stored."""
        result = self._execute(
            "SELECT * FROM portfolio_snapshots WHERE account_id = ? ORDER BY snapshot_id ASC",
            (account_id,),
        )
        return [self._row_to_snapshot(row) for row in result.rows]

    def list_all(self) -> List[PortfolioSnapshot]:
        result = self._execute("SELECT * FROM portfolio_snapshots ORDER BY snapshot_id ASC")
        return [self._row_to_snapshot(row) for row in result.rows]

    def list_by_account_for_equity_curve(
        self,
        account_id: str,
        *,
        start_timestamp: Optional[str] = None,
        end_timestamp: Optional[str] = None,
    ) -> List[PortfolioSnapshot]:
        """In time order, also when a snapshot was stored late. Both bounds are inclusive and
        compared as text, so they need the same ISO-8601 form as the stored ``timestamp``."""
        sql = "SELECT * FROM portfolio_snapshots WHERE account_id = ?"
        params: List[object] = [account_id]

        if start_timestamp is not None:
            sql += " AND timestamp >= ?"
            params.append(start_timestamp)
        if end_timestamp is not None:
            sql += " AND timestamp <= ?"
            params.append(end_timestamp)

        sql += " ORDER BY timestamp ASC, snapshot_id ASC"

        result = self._execute(sql, tuple(params))
        return [self._row_to_snapshot(row) for row in result.rows]

    def get_latest_by_account(self, account_id: str) -> Optional[PortfolioSnapshot]:
        """The snapshot that was stored last, even if its ``timestamp`` is not the latest."""
        result = self._execute(
            """
            SELECT * FROM portfolio_snapshots
            WHERE account_id = ?
            ORDER BY snapshot_id DESC
            LIMIT 1
            """,
            (account_id,),
        )
        return self._row_to_snapshot(result.rows[0]) if result.rows else None

    @staticmethod
    def _row_to_snapshot(row) -> PortfolioSnapshot:
        # The column does not exist before migration 29.
        try:
            valuation_status = row["valuation_status"]
        except KeyError:
            valuation_status = None
        return PortfolioSnapshot(
            snapshot_id=row["snapshot_id"],
            account_id=row["account_id"],
            cash=row["cash"],
            market_value=row["market_value"],
            equity=row["equity"],
            realized_pnl=row["realized_pnl"],
            unrealized_pnl=row["unrealized_pnl"],
            exposure=row["exposure"],
            drawdown=row["drawdown"],
            timestamp=row["timestamp"],
            valuation_status=valuation_status,
        )