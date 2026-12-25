"""ExecutionPolicy: lot size and trading costs of the paper account, from environment variables.

Rates are fractions of the order value. The defaults add up to the 0.4% round trip that
``Business.factor_model`` charges the v2/v3 picks, so paper results and the evaluation use the
same costs. ``slippage_*`` and ``buying_power_policy`` are loaded but nothing reads them yet.
"""

from __future__ import annotations

from dataclasses import dataclass

from Core.config import config
from Database.account_constants import IDX_LOT_SIZE_SHARES

_DEFAULT_LOT_SIZE: int = IDX_LOT_SIZE_SHARES
_DEFAULT_BUY_FEE_RATE: float = 0.0015  # typical IDX broker commission
_DEFAULT_SELL_FEE_RATE: float = 0.0015
_DEFAULT_SELL_TAX_RATE: float = 0.001  # final income tax on IDX sales
_DEFAULT_SLIPPAGE_ENABLED: bool = False
_DEFAULT_SLIPPAGE_RATE: float = 0.0

#: The only buying-power rule: an order may use the cash of the account, no credit.
BUYING_POWER_POLICY_CASH_ONLY: str = "cash_only"

_DEFAULT_BUYING_POWER_POLICY: str = BUYING_POWER_POLICY_CASH_ONLY


@dataclass(frozen=True)
class ExecutionPolicy:
    """Lot size in shares and cost rates as fractions of the order value.

    There is no buy tax rate because IDX taxes only sales.
    """

    lot_size: int = _DEFAULT_LOT_SIZE
    buy_fee_rate: float = _DEFAULT_BUY_FEE_RATE
    sell_fee_rate: float = _DEFAULT_SELL_FEE_RATE
    sell_tax_rate: float = _DEFAULT_SELL_TAX_RATE
    slippage_enabled: bool = _DEFAULT_SLIPPAGE_ENABLED
    slippage_rate: float = _DEFAULT_SLIPPAGE_RATE
    buying_power_policy: str = _DEFAULT_BUYING_POWER_POLICY

    def fee_and_tax(self, action: str, order_value: float) -> tuple[float, float]:
        """Broker fee and tax in rupiah. IDX taxes only sales."""
        if action == "BUY":
            return order_value * self.buy_fee_rate, 0.0
        return order_value * self.sell_fee_rate, order_value * self.sell_tax_rate


def load_execution_policy() -> ExecutionPolicy:
    """Build the policy from the environment. Every variable is optional.

        EXECUTION_LOT_SIZE             (int,   default 100)
        EXECUTION_BUY_FEE_RATE         (float, default 0.0015)
        EXECUTION_SELL_FEE_RATE        (float, default 0.0015)
        EXECUTION_SELL_TAX_RATE        (float, default 0.001)
        EXECUTION_SLIPPAGE_ENABLED     (bool,  default False)
        EXECUTION_SLIPPAGE_RATE        (float, default 0.0)
        EXECUTION_BUYING_POWER_POLICY  (str,   default "cash_only")

    Raises:
        ConfigurationError: a variable has a value of the wrong type.
    """
    return ExecutionPolicy(
        lot_size=config.get_int("EXECUTION_LOT_SIZE", _DEFAULT_LOT_SIZE),
        buy_fee_rate=config.get_float("EXECUTION_BUY_FEE_RATE", _DEFAULT_BUY_FEE_RATE),
        sell_fee_rate=config.get_float("EXECUTION_SELL_FEE_RATE", _DEFAULT_SELL_FEE_RATE),
        sell_tax_rate=config.get_float("EXECUTION_SELL_TAX_RATE", _DEFAULT_SELL_TAX_RATE),
        slippage_enabled=config.get_bool("EXECUTION_SLIPPAGE_ENABLED", _DEFAULT_SLIPPAGE_ENABLED),
        slippage_rate=config.get_float("EXECUTION_SLIPPAGE_RATE", _DEFAULT_SLIPPAGE_RATE),
        buying_power_policy=config.get_str(
            "EXECUTION_BUYING_POWER_POLICY", _DEFAULT_BUYING_POWER_POLICY
        ),
    )
