from __future__ import annotations

from typing import List

from Database.models import Account, Position, RankingSnapshot, Trade
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class PerformanceRepository(BasePersistenceRepository):
    """Read-only: every trade, position, account and ranking snapshot."""

    def get_all_trades(self) -> List[Trade]:
        """In the order the trades happened (``executed_at``), not the order they were stored."""
        result = self._execute("SELECT * FROM trades ORDER BY executed_at ASC")
        return [self._row_to_trade(row) for row in result.rows]

    def get_all_positions(self) -> List[Position]:
        result = self._execute("SELECT * FROM positions ORDER BY position_id ASC")
        return [self._row_to_position(row) for row in result.rows]

    def get_all_accounts(self) -> List[Account]:
        result = self._execute("SELECT * FROM accounts ORDER BY account_id ASC")
        return [self._row_to_account(row) for row in result.rows]

    def get_all_snapshots(self) -> List[RankingSnapshot]:
        result = self._execute("SELECT * FROM ranking_snapshots ORDER BY snapshot_id ASC")
        return [self._row_to_snapshot(row) for row in result.rows]

    @staticmethod
    def _row_to_trade(row) -> Trade:
        return Trade(
            trade_id=row["trade_id"],
            order_id=row["order_id"],
            account_id=row["account_id"],
            symbol=row["symbol"],
            action=row["action"],
            quantity=row["quantity"],
            fill_price=row["fill_price"],
            fee=row["fee"],
            tax=row["tax"],
            executed_at=row["executed_at"],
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
        )

    @staticmethod
    def _row_to_account(row) -> Account:
        return Account(
            account_id=row["account_id"],
            account_name=row["account_name"],
            mode=row["mode"],
            currency=row["currency"],
            asset_class=row["asset_class"],
            cash=row["cash"],
            equity=row["equity"],
            buying_power=row["buying_power"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_snapshot(row) -> RankingSnapshot:
        # Five of these columns do not exist before migration 11.
        keys = row.keys() if hasattr(row, "keys") else {}
        return RankingSnapshot(
            snapshot_id=row["snapshot_id"],
            scan_time=row["scan_time"],
            symbol=row["symbol"],
            recommendation=row["recommendation"],
            confidence=row["confidence"],
            priority=row["priority"],
            rank=row["rank"],
            status=row["status"] if "status" in keys else "success",
            score=row["score"] if "score" in keys else None,
            score_breakdown_json=row["score_breakdown_json"] if "score_breakdown_json" in keys else None,
            evidence_summary=row["evidence_summary"] if "evidence_summary" in keys else None,
            error_message=row["error_message"] if "error_message" in keys else None,
        )