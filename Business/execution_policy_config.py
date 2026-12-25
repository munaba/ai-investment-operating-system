"""ExecutionPolicy -- Activation 3.3 STEP 2 (Implementasi Atomik).

Single source of truth for the execution-related parameters listed in
this Activation's scope:

    * IDX lot size
    * buy fee (rate)
    * sell fee (rate)
    * sell tax (rate)
    * optional slippage (enabled flag + rate)
    * buying power policy

The rates are fractions of the order value; ``resolve_fee_tax`` multiplies
them. This module only defines and loads them.
The IDX defaults add up to the 0.4% round trip that ``Business.factor_model``
charges the v2/v3 picks, so paper results and the evaluation use the same
costs. ``slippage_*`` and ``buying_power_policy`` are not read by any
computation yet.

Values are read from environment variables via the existing
``Core.config.config`` singleton -- the same pattern
``Core.approval_config.build_approval_port``,
``Database.database_config.DatabaseConfig.from_env``, and
``Business.ranking_weights_config.load_ranking_weights`` already use
in this codebase. This module does not introduce a new configuration
mechanism, per Ketentuan 3 ("gunakan mekanisme config/domain yang
sudah dipakai project").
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

#: Named buying-power comparison strategies. Only one exists today --
#: "cash_only" -- naming the exact comparison
#: ``PaperTradingEngine``'s gate 8 already performs
#: (``account.cash < quantity * requested_price``). Not consulted by
#: any gate yet (see module docstring); recorded here so the *name*
#: of today's implicit behaviour is canonical from this STEP onward,
#: ready for a future Activation to add a second strategy and a real
#: switch.
BUYING_POWER_POLICY_CASH_ONLY: str = "cash_only"

_DEFAULT_BUYING_POWER_POLICY: str = BUYING_POWER_POLICY_CASH_ONLY


@dataclass(frozen=True)
class ExecutionPolicy:
    """Canonical execution-parameter value object.

    Immutable (``frozen=True``), mirroring ``Business.
    ranking_weights_config.RankingWeights``: an ``ExecutionPolicy``
    instance is a value snapshot handed to one ``ExecutionService``/
    ``PaperTradingEngine`` at construction time, not a live, mutable
    settings object other code can reach in and change out from under
    an in-flight call.

    Attributes:
        lot_size: IDX minimum tradable lot size, in shares. Consumed
            by ``PaperTradingEngine``'s "IDX lot size valid" pre-trade
            gate. Default reproduces
            ``Database.account_constants.IDX_LOT_SIZE_SHARES``.
        buy_fee_rate: Broker fee on BUY, as a fraction of order value.
        sell_fee_rate: Broker fee on SELL, as a fraction of order value.
        sell_tax_rate: Tax on SELL, as a fraction of order value. IDX
            does not tax BUY trades, hence no ``buy_tax_rate`` field.
        slippage_enabled: Whether an execution-price slippage model is
            active. Default ``False`` reproduces Sprint 4's documented
            "no slippage" model. Not consulted by any computation yet.
        slippage_rate: Placeholder slippage parameter, only meaningful
            once ``slippage_enabled`` is ``True`` and a future
            Activation implements the slippage formula. Default
            ``0.0``.
        buying_power_policy: Name of the buying-power comparison
            strategy. Default ``"cash_only"`` names
            ``PaperTradingEngine`` gate 8's existing comparison; not
            yet consulted by that gate (see module docstring).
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
    """Load ``ExecutionPolicy`` from environment configuration.

    This is the one canonical place ``ExecutionService`` and
    ``PaperTradingEngine`` (via their constructor defaults) and any
    operator/deployment reads/sets execution parameters from -- "satu
    source of truth" (Activation 3.3 Ketentuan 1).

    Env vars read (all optional; each falls back independently):

        EXECUTION_LOT_SIZE             (int,   default 100)
        EXECUTION_BUY_FEE_RATE         (float, default 0.0015)
        EXECUTION_SELL_FEE_RATE        (float, default 0.0015)
        EXECUTION_SELL_TAX_RATE        (float, default 0.001)
        EXECUTION_SLIPPAGE_ENABLED     (bool,  default False)
        EXECUTION_SLIPPAGE_RATE        (float, default 0.0)
        EXECUTION_BUYING_POWER_POLICY  (str,   default "cash_only")

    Returns:
        An ``ExecutionPolicy`` instance.

    Raises:
        ConfigurationError: propagated unchanged from
            ``Core.config.Config``'s typed getters if one of the env
            vars above is set to a value of the wrong type.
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
