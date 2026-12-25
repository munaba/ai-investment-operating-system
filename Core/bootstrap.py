"""The first data a new database needs: the default paper account and a ``.env.example`` file.

Runs after the migrations in ``Core.init_command``. Every step can run again and never changes data
that is already there.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

from Core.exceptions import BootstrapError
from Database.models import Account
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.watchlist_repository import WatchlistRepository

# The default paper account. ``init`` finds it by ``account_id``, so it never creates a second one.

DEFAULT_PAPER_ACCOUNT_ID: str = "paper"
DEFAULT_PAPER_ACCOUNT_NAME: str = "Munaba"
DEFAULT_PAPER_ACCOUNT_MODE: str = "paper"
DEFAULT_PAPER_ACCOUNT_ASSET_CLASS: str = "stock_id"
DEFAULT_PAPER_ACCOUNT_CURRENCY: str = "IDR"

#: Starting cash, equity and buying power in IDR. The same value as ``DEFAULT_ACCOUNT_BALANCE`` in
#: ``Database.account_constants``.
DEFAULT_PAPER_ACCOUNT_BALANCE: float = 100_000_000.0

#: Content of ``.env.example``. Placeholders only, never a real credential.
CONFIG_TEMPLATE_CONTENT: str = """# AIOS configuration template (Activation 1.4)
# Safe to commit: placeholders only, no real credentials.
# Copy to `.env` and fill in real values locally -- `.env` itself is
# already listed in .gitignore and must stay that way.
# Every setting, including the kill switches and risk limits, is explained
# in Docs/CONFIGURATION.md.

# Telegram: needed for notifications and for the bot commands.
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=

# Paper trading costs, as a fraction of the order value. These are the
# defaults; set your broker's own rates here.
# EXECUTION_BUY_FEE_RATE=0.0015
# EXECUTION_SELL_FEE_RATE=0.0015
# EXECUTION_SELL_TAX_RATE=0.001

# Second copy of every daily backup, on another disk or a synced folder.
# Empty = off. The newest 14 are kept there too.
# BACKUP_MIRROR_DIR=
"""


@dataclass
class BootstrapStepResult:
    """One finished step, for the ``init`` report. ``status`` is ``created``, ``already_exists`` or
    ``verified`` (only read)."""

    step: str
    status: str
    detail: str


def ensure_default_paper_account(account_repository: AccountRepository) -> tuple[Account, bool]:
    """Return ``(account, created)``. An existing account is left as it is, balances included."""
    existing = account_repository.get_by_id(DEFAULT_PAPER_ACCOUNT_ID)
    if existing is not None:
        return existing, False

    account = account_repository.create(
        account_id=DEFAULT_PAPER_ACCOUNT_ID,
        account_name=DEFAULT_PAPER_ACCOUNT_NAME,
        mode=DEFAULT_PAPER_ACCOUNT_MODE,
        currency=DEFAULT_PAPER_ACCOUNT_CURRENCY,
        asset_class=DEFAULT_PAPER_ACCOUNT_ASSET_CLASS,
        cash=DEFAULT_PAPER_ACCOUNT_BALANCE,
        equity=DEFAULT_PAPER_ACCOUNT_BALANCE,
        buying_power=DEFAULT_PAPER_ACCOUNT_BALANCE,
    )
    return account, True


def ensure_watchlist_ready(watchlist_repository: WatchlistRepository) -> int:
    """Return the number of symbols. Writes nothing: an empty watchlist is fine."""
    return len(watchlist_repository.list_all())


def ensure_config_template(path: Path) -> bool:
    """Create the file if it is missing, and return whether that happened. Never overwrites it."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CONFIG_TEMPLATE_CONTENT, encoding="utf-8")
    return True


def run_bootstrap(
    account_repository: AccountRepository,
    watchlist_repository: WatchlistRepository,
    config_template_path: Path,
) -> List[BootstrapStepResult]:
    """Run the steps in order and stop at the first failure.

    Raises:
        BootstrapError: ``step`` names the failed step and ``original`` is the cause.
    """
    results: List[BootstrapStepResult] = []

    try:
        account, created = ensure_default_paper_account(account_repository)
    except Exception as exc:  # noqa: BLE001 -- wrapped below, not swallowed
        raise BootstrapError("default_paper_account", exc) from exc
    results.append(
        BootstrapStepResult(
            step="default_paper_account",
            status="created" if created else "already_exists",
            detail=(
                f"account_id={account.account_id!r} account_name={account.account_name!r} "
                f"currency={account.currency!r} cash={account.cash}"
            ),
        )
    )

    try:
        symbol_count = ensure_watchlist_ready(watchlist_repository)
    except Exception as exc:  # noqa: BLE001
        raise BootstrapError("watchlist", exc) from exc
    results.append(
        BootstrapStepResult(step="watchlist", status="verified", detail=f"symbols={symbol_count}")
    )

    try:
        config_created = ensure_config_template(config_template_path)
    except Exception as exc:  # noqa: BLE001
        raise BootstrapError("config_template", exc) from exc
    results.append(
        BootstrapStepResult(
            step="config_template",
            status="created" if config_created else "already_exists",
            detail=str(config_template_path),
        )
    )

    return results