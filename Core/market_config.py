"""How a stock code is written for the price provider."""
from __future__ import annotations


def resolve_provider_symbol(symbol: str) -> str:
    """``BBCA`` -> ``BBCA.JK`` (Yahoo). A code that already names its exchange stays."""
    return symbol if "." in symbol else f"{symbol}.JK"
