"""The product mode (``AIOS_PRODUCT_MODE``) and what it allows.

There is one mode, ``decision_copilot``: decision support and paper trading, no live orders. AIOS
has no broker code. A future live order path must check this module first, so that live trading is
never on by accident. Today only ``doctor`` reads it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

#: The only known mode. Add a new one here, not as a check somewhere else.
DECISION_COPILOT = "decision_copilot"

_ENV_VAR = "AIOS_PRODUCT_MODE"

_KNOWN_MODES = (DECISION_COPILOT,)


@dataclass(frozen=True)
class ProductModeStatus:
    """The mode and what it allows. ``recognized`` is False for an unknown value: that is a
    configuration error, and an unknown mode is never treated as safe."""

    mode: str
    recognized: bool
    live_execution_disabled: bool
    broker_credentials_required: bool


def active_product_mode_name() -> str:
    """The raw value, not validated. Unset means ``decision_copilot``."""
    return os.environ.get(_ENV_VAR, DECISION_COPILOT)


def resolve_product_mode() -> ProductModeStatus:
    """Never raises. An unknown mode gets ``recognized=False`` and the safest flags: live execution
    disabled, broker credentials required."""
    mode = active_product_mode_name()
    if mode not in _KNOWN_MODES:
        return ProductModeStatus(
            mode=mode,
            recognized=False,
            live_execution_disabled=True,
            broker_credentials_required=True,
        )
    return ProductModeStatus(
        mode=mode,
        recognized=True,
        live_execution_disabled=True,
        broker_credentials_required=False,
    )
