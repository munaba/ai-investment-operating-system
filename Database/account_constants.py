from __future__ import annotations

# Allowed values of an account, used by AccountRepository and by the CHECK
# constraints in migrations_accounts. An existing database keeps the constraint it was
# created with, so a new value also needs a new migration.
ACCOUNT_MODES: tuple[str, ...] = ("paper", "live")
ACCOUNT_ASSET_CLASSES: tuple[str, ...] = ("stock_id", "stock_us", "crypto", "forex")

#: In account currency (IDR). Equal to Core.bootstrap.DEFAULT_PAPER_ACCOUNT_BALANCE, which is a
#: separate constant. This one only sets the order limit below.
DEFAULT_ACCOUNT_BALANCE: float = 100_000_000.0

#: One IDX lot is 100 shares. Orders must be a multiple of this.
IDX_LOT_SIZE_SHARES: int = 100

#: Highest value of one order (quantity x requested price), in account currency. The
#: RISK_MAX_ORDER_VALUE setting replaces it. The default allows a whole starting balance.
DEFAULT_RISK_MAX_ORDER_VALUE: float = DEFAULT_ACCOUNT_BALANCE