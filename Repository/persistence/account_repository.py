from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from Core.exceptions import ValidationError
from Database.account_constants import ACCOUNT_ASSET_CLASSES, ACCOUNT_MODES
from Database.models import Account
from Repository.persistence.base_persistence_repository import BasePersistenceRepository


class AccountRepository(BasePersistenceRepository):
    """Trading accounts. The caller chooses ``account_id`` (for example ``"paper"``).

    There is no delete, because orders, trades and positions point to the account. The allowed modes
    and asset classes are in ``Database.account_constants``; the table's CHECK constraints use the
    same lists.
    """

    def create(
        self,
        account_id: str,
        account_name: str,
        mode: str,
        currency: str,
        asset_class: str,
        cash: float,
        equity: float,
        buying_power: float,
    ) -> Account:
        """Raises ``ValidationError`` for an unknown mode or asset class, and ``RepositoryError``
        when the id or the name is already used."""
        self._validate_mode(mode)
        self._validate_asset_class(asset_class)

        now = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            INSERT INTO accounts
                (account_id, account_name, mode, currency, asset_class,
                 cash, equity, buying_power, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (account_id, account_name, mode, currency, asset_class,
             cash, equity, buying_power, now, now),
        )
        return Account(
            account_id=account_id,
            account_name=account_name,
            mode=mode,
            currency=currency,
            asset_class=asset_class,
            cash=cash,
            equity=equity,
            buying_power=buying_power,
            created_at=now,
            updated_at=now,
        )

    def get_by_id(self, account_id: str) -> Optional[Account]:
        result = self._execute("SELECT * FROM accounts WHERE account_id = ?", (account_id,))
        return self._row_to_account(result.rows[0]) if result.rows else None

    def get_by_name(self, account_name: str) -> Optional[Account]:
        result = self._execute("SELECT * FROM accounts WHERE account_name = ?", (account_name,))
        return self._row_to_account(result.rows[0]) if result.rows else None

    def list_all(self) -> List[Account]:
        result = self._execute("SELECT * FROM accounts ORDER BY account_id ASC")
        return [self._row_to_account(row) for row in result.rows]

    def update_balances(
        self, account_id: str, cash: float, equity: float, buying_power: float
    ) -> None:
        """Overwrite the balances. An unknown ``account_id`` is ignored without an error."""
        updated_at = datetime.now(timezone.utc).isoformat()
        self._execute(
            """
            UPDATE accounts
            SET cash = ?, equity = ?, buying_power = ?, updated_at = ?
            WHERE account_id = ?
            """,
            (cash, equity, buying_power, updated_at, account_id),
        )

    @staticmethod
    def _validate_mode(mode: str) -> None:
        if mode not in ACCOUNT_MODES:
            raise ValidationError(
                f"Invalid mode '{mode}': must be one of {list(ACCOUNT_MODES)}",
                details={"mode": mode},
            )

    @staticmethod
    def _validate_asset_class(asset_class: str) -> None:
        if asset_class not in ACCOUNT_ASSET_CLASSES:
            raise ValidationError(
                f"Invalid asset_class '{asset_class}': must be one of "
                f"{list(ACCOUNT_ASSET_CLASSES)}",
                details={"asset_class": asset_class},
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
