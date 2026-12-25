"""AccountBalanceService: applies the cash effect of a stored trade to its account.

    BUY   cash - (quantity * fill_price + fee + tax)
    SELL  cash + quantity * fill_price - fee - tax

``equity`` and ``buying_power`` are written back unchanged. Nothing computes them, so do not read
``Account.equity`` as a valuation.
"""

from __future__ import annotations

from Core.exceptions import ValidationError
from Database.models import Account, Trade
from Repository.persistence.account_repository import AccountRepository

_VALID_ACTIONS = ("BUY", "SELL")


def compute_buy_required_cash(gross_value: float, fee: float, tax: float) -> float:
    """Cash a BUY needs. ``PaperTradingEngine`` checks an order with the same function, so the check
    and the later debit cannot disagree.
    """
    return gross_value + fee + tax


class AccountBalanceService:
    """Changes ``Account.cash`` and nothing else."""

    def __init__(self, account_repository: AccountRepository) -> None:
        self._account_repository = account_repository

    def apply_trade(self, trade: Trade) -> Account:
        """Debit or credit the account of ``trade`` and return the updated account.

        Raises:
            ValidationError: unknown account or action, or the cash would become negative. For a
                SELL that needs costs above the proceeds. Nothing is written in these cases.
        """
        if trade.action not in _VALID_ACTIONS:
            raise ValidationError(
                f"Cannot apply trade {trade.trade_id}: unknown action '{trade.action}'",
                details={"trade_id": trade.trade_id, "action": trade.action},
            )

        account = self._account_repository.get_by_id(trade.account_id)
        if account is None:
            raise ValidationError(
                f"Account {trade.account_id} not found",
                details={"account_id": trade.account_id},
            )

        gross_value = trade.quantity * trade.fill_price

        if trade.action == "BUY":
            required_cash = compute_buy_required_cash(gross_value, trade.fee, trade.tax)
            if required_cash > account.cash:
                raise ValidationError(
                    f"Insufficient cash for account {trade.account_id}: "
                    f"required {required_cash} (gross_value {gross_value} + fee "
                    f"{trade.fee} + tax {trade.tax}) exceeds cash {account.cash}",
                    details={
                        "account_id": trade.account_id,
                        "cash": account.cash,
                        "gross_value": gross_value,
                        "fee": trade.fee,
                        "tax": trade.tax,
                        "required_cash": required_cash,
                    },
                )
            new_cash = account.cash - required_cash
        else:  # SELL
            new_cash = account.cash + gross_value - trade.fee - trade.tax
            if new_cash < 0:
                raise ValidationError(
                    f"Insufficient cash for account {trade.account_id}: "
                    f"applying SELL (gross_value {gross_value} - fee {trade.fee} - "
                    f"tax {trade.tax}) would drive cash negative from {account.cash}",
                    details={
                        "account_id": trade.account_id,
                        "cash": account.cash,
                        "gross_value": gross_value,
                        "fee": trade.fee,
                        "tax": trade.tax,
                        "resulting_cash": new_cash,
                    },
                )

        self._account_repository.update_balances(
            account_id=account.account_id,
            cash=new_cash,
            equity=account.equity,
            buying_power=account.buying_power,
        )

        # Read again: the repository sets ``updated_at``.
        return self._account_repository.get_by_id(account.account_id)