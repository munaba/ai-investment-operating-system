from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Sequence

from Core.logger import get_logger
from .base_database import BaseDatabase
from .models import MigrationRecord
from .schema import BOOTSTRAP_STATEMENTS

logger = get_logger(__name__)


@dataclass
class Migration:
    """One schema change.

    Attributes:
        version: Unique number over all migration files; lower versions run first.
        name: Short description, stored in ``schema_migrations``.
        up_statements: SQL statements, run in order.
    """

    version: int
    name: str
    up_statements: List[str] = field(default_factory=list)


class MigrationRunner:
    """Applies the migrations that ``schema_migrations`` does not list yet."""

    def __init__(self, database: BaseDatabase) -> None:
        self._database = database

    def ensure_bootstrap_schema(self) -> None:
        """Create the ``schema_migrations`` table when it is missing."""
        for statement in BOOTSTRAP_STATEMENTS:
            self._database.execute(statement)

    def applied_versions(self) -> List[int]:
        """Return the versions already applied, in no fixed order."""
        result = self._database.execute("SELECT version FROM schema_migrations")
        return [int(row["version"]) for row in result.rows]

    def _pending(self, migrations: Sequence[Migration]) -> List[Migration]:
        """Return the migrations not applied yet, sorted by version."""
        already_applied = set(self.applied_versions())
        return sorted(
            (m for m in migrations if m.version not in already_applied),
            key=lambda m: m.version,
        )

    def apply(self, migrations: Sequence[Migration]) -> List[MigrationRecord]:
        """Apply all pending migrations and return a record of each.

        An exclusive lock keeps two processes from migrating at the same time. The batch is
        atomic: when one migration fails, all migrations of this call are rolled back.

        Raises:
            DatabaseError: If a statement fails.
        """
        self.ensure_bootstrap_schema()

        # Skip the exclusive lock when there is nothing to do.
        if not self._pending(migrations):
            return []

        applied_records: List[MigrationRecord] = []
        self._database.begin(exclusive=True)
        try:
            # Check again: another process may have migrated while this one waited for the lock.
            pending = self._pending(migrations)
            for migration in pending:
                applied_at = datetime.now(timezone.utc).isoformat()
                self._database.begin()  # nested: SAVEPOINT
                try:
                    for statement in migration.up_statements:
                        self._database.execute(statement)
                    self._database.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (migration.version, migration.name, applied_at),
                    )
                    self._database.commit()  # RELEASE SAVEPOINT
                except Exception:
                    self._database.rollback()  # ROLLBACK TO SAVEPOINT
                    raise

                record = MigrationRecord(version=migration.version, name=migration.name, applied_at=applied_at)
                applied_records.append(record)
                logger.debug(f"Applied migration {migration.version} '{migration.name}'")

            self._database.commit()  # commits the exclusive outer transaction
        except Exception:
            self._database.rollback()  # rolls back the whole batch
            raise

        return applied_records