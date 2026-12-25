from __future__ import annotations

"""Activation 1.4 -- application bootstrap data for ``python main.py init``.

Runs *after* ``Core.init_command.run_init`` has applied every schema
migration. Where migration is responsible for structure, this module is
responsible for the minimum application data AIOS needs to be usable
without manual database configuration:

  * a default paper account (deterministic identity, never duplicated,
    never reset on rerun);
  * confirmation the watchlist is readable (it starts empty -- schema
    alone already guarantees that, see module docstring below, so this
    step verifies rather than seeds);
  * a safe, secret-free ``.env.example`` template, created only if
    absent.

Reuses existing abstractions rather than reimplementing them:
``Repository.persistence.account_repository.AccountRepository`` and
``Repository.persistence.watchlist_repository.WatchlistRepository``,
both already constructed the same way ``Core.composition_root`` builds
them (``Repository(database_manager)``) -- no new persistence code, no
bypassing the repository layer.

Domain decisions this module encodes (explicitly confirmed, not
invented -- see the Activation 1.4 audit/report that preceded this
module):

  * default paper account: ``account_id="paper"``,
    ``account_name="Munaba"``, ``mode="paper"``,
    ``asset_class="stock_id"``, ``currency="IDR"``.
  * initial balance: reuses the value of
    ``Core.analysis_pipeline._DEFAULT_ACCOUNT_BALANCE`` (100,000,000)
    -- the only existing "default account balance" convention already
    in source (used there as the position-sizing fallback when no
    account balance is otherwise known). Not re-imported directly
    (that name is private to its own module) but the same number, for
    the same reason: it is the sole established default, not a new
    invention. Flagged explicitly in the Activation 1.4 report for the
    user to override if a different default balance is wanted.

Watchlist: the ``watchlist`` table (``Database.migrations_watchlist``)
is already part of the canonical migration registry
(``Database.migration_registry.all_migrations``) that ``run_init``
applies before this module ever runs, so a fresh database already has
an empty ``watchlist`` table with zero rows -- there is no separate
watchlist "header" entity to create (see
``Repository.persistence.watchlist_repository.WatchlistRepository``'s
own docstring: a flat ``ticker``/``added_at`` table, no surrogate id).
``ensure_watchlist_ready`` therefore never inserts anything -- it only
proves the repository can read the table, which is also the evidence
``python main.py doctor`` needs (Section 13).

Config template: written only when ``.env.example`` does not exist.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import List

from Core.exceptions import BootstrapError
from Database.models import Account
from Repository.persistence.account_repository import AccountRepository
from Repository.persistence.watchlist_repository import WatchlistRepository

# --- Default paper account (confirmed domain decision) ----------------

DEFAULT_PAPER_ACCOUNT_ID: str = "paper"
DEFAULT_PAPER_ACCOUNT_NAME: str = "Munaba"
DEFAULT_PAPER_ACCOUNT_MODE: str = "paper"
DEFAULT_PAPER_ACCOUNT_ASSET_CLASS: str = "stock_id"
DEFAULT_PAPER_ACCOUNT_CURRENCY: str = "IDR"

#: Initial cash/equity/buying_power for the default paper account.
#: Reuses the same value as ``Core.analysis_pipeline._DEFAULT_ACCOUNT_BALANCE``
#: -- see module docstring above for why this specific number, and that
#: it is an assumption flagged for override, not a Section-6-style
#: confirmed decision like the identity fields above it.
DEFAULT_PAPER_ACCOUNT_BALANCE: float = 100_000_000.0

#: Safe-to-commit configuration template.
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
    """One completed bootstrap step, for reporting only.

    Attributes:
        step: Short machine-readable step name (matches the ``step``
            a ``BootstrapError`` would carry if this step had failed).
        status: ``"created"`` (new data written this run),
            ``"already_exists"`` (idempotent no-op), or ``"verified"``
            (read-only confirmation, e.g. the watchlist).
        detail: Human-readable extra context for the ``init`` report.
    """

    step: str
    status: str
    detail: str


def ensure_default_paper_account(account_repository: AccountRepository) -> tuple[Account, bool]:
    """Ensure the default paper account exists, without touching it if it does.

    Idempotency key: ``account_id`` (the table's own PRIMARY KEY) --
    looked up via the existing ``AccountRepository.get_by_id``, never a
    new UUID, never a fresh row on rerun.

    Args:
        account_repository: Existing repository instance to use.

    Returns:
        ``(account, created)`` -- ``account`` is the pre-existing row
        if one was found, or the freshly created one; ``created`` is
        ``True`` only if this call inserted it.

    Raises:
        RepositoryError: If the underlying statement fails (propagated
            unchanged -- ``run_bootstrap`` is what wraps this into a
            ``BootstrapError``, not this function).
    """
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
    """Confirm the watchlist is readable, without writing anything.

    The ``watchlist`` table's migration is already part of the
    canonical registry ``run_init`` applies before this function ever
    runs, so a fresh watchlist already has zero rows -- this function
    never adds a ticker, placeholder, or header row (Section 7).

    Args:
        watchlist_repository: Existing repository instance to use.

    Returns:
        The current number of symbols on the watchlist (``0`` on a
        fresh environment; unchanged if the user already has symbols).

    Raises:
        RepositoryError: If the underlying statement fails.
    """
    return len(watchlist_repository.list_all())


def ensure_config_template(path: Path) -> bool:
    """Create ``path`` with ``CONFIG_TEMPLATE_CONTENT`` if absent.

    Never overwrites an existing file, even if its content has since
    been modified by the user (Section 8 / Scenario E) -- presence is
    the only check performed.

    Args:
        path: Where the template should live (e.g. ``<project
            root>/.env.example``).

    Returns:
        ``True`` if this call created the file, ``False`` if it
        already existed and was left untouched.

    Raises:
        OSError: If the parent directory cannot be created or the file
            cannot be written (e.g. permissions, path collides with an
            existing non-directory).
    """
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
    """Run every Activation 1.4 bootstrap step, in the deterministic order
    from Section 4: default paper account, then watchlist, then config
    template.

    Each step's own exception (whatever type it naturally raises) is
    caught and re-raised as a single ``BootstrapError`` carrying that
    step's name, so ``Core.init_command.run_init`` can report exactly
    which step failed (Section 12) without needing to inspect exception
    types itself. A failure in one step does not attempt the later
    steps.

    Args:
        account_repository: Existing repository instance to use.
        watchlist_repository: Existing repository instance to use.
        config_template_path: Where the safe config template should
            live if it does not already exist.

    Returns:
        One ``BootstrapStepResult`` per completed step, in order.

    Raises:
        BootstrapError: If any step fails. ``.step`` names which one;
            ``.original`` is the underlying exception.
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