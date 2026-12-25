"""Manual backup, check and restore of the SQLite database.

The copy uses SQLite's online backup API. In WAL mode a plain file copy can miss data
that is still in the ``-wal`` file. A backup is a complete database file, so a restore
only puts it back in place.
"""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from Core.exceptions import DatabaseError
from Core.logger import get_logger

logger = get_logger(__name__)

#: UTC, and sortable as text.
_BACKUP_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"


def default_backup_dir(db_path: Path) -> Path:
    """Return the ``backups`` folder next to the database file. Does not create it."""
    return db_path.parent / "backups"


def _timestamped_backup_path(db_path: Path, backup_dir: Path) -> Path:
    """Return a path such as ``aios_20260813T101530Z.db``."""
    timestamp = datetime.now(timezone.utc).strftime(_BACKUP_TIMESTAMP_FORMAT)
    return backup_dir / f"{db_path.stem}_{timestamp}.db"


def create_backup(db_path: Path, backup_dir: Optional[Path] = None) -> Path:
    """Copy the database to a new file and return its path. The source stays usable.

    The result is not checked here; call ``verify_backup`` for that.

    Args:
        backup_dir: Defaults to ``default_backup_dir``. Created when missing.

    Raises:
        DatabaseError: If the database does not exist or the copy fails. A partial
            file is deleted first.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        raise DatabaseError(f"Cannot back up: database file does not exist at '{db_path}'.")

    target_dir = Path(backup_dir) if backup_dir is not None else default_backup_dir(db_path)
    target_dir.mkdir(parents=True, exist_ok=True)
    backup_path = _timestamped_backup_path(db_path, target_dir)

    # Read-only, so a backup can never change the live database.
    source_uri = f"file:{db_path.as_posix()}?mode=ro"
    source_conn = sqlite3.connect(source_uri, uri=True)
    try:
        dest_conn = sqlite3.connect(str(backup_path))
        try:
            source_conn.backup(dest_conn)
        finally:
            dest_conn.close()
    except sqlite3.Error as exc:
        if backup_path.exists():
            backup_path.unlink()
        raise DatabaseError(f"Backup failed for '{db_path}': {exc}") from exc
    finally:
        source_conn.close()

    logger.info("Database backup created: '%s' -> '%s'", db_path, backup_path)
    return backup_path


def verify_backup(backup_path: Path) -> bool:
    """Return whether the file opens as SQLite and passes ``PRAGMA integrity_check``."""
    backup_path = Path(backup_path)
    if not backup_path.exists():
        return False
    try:
        conn = sqlite3.connect(str(backup_path))
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return row is not None and row[0] == "ok"


def restore_backup(backup_path: Path, target_db_path: Path) -> Path:
    """Overwrite ``target_db_path`` with a checked backup and return that path.

    Close every connection to the target first.

    Raises:
        DatabaseError: If the backup is missing or damaged. The target is untouched.
    """
    backup_path = Path(backup_path)
    target_db_path = Path(target_db_path)
    if not verify_backup(backup_path):
        raise DatabaseError(
            f"Refusing to restore: '{backup_path}' is missing or is not a valid SQLite backup."
        )
    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    # A -wal/-shm left by the old database would be replayed on top of the
    # restored file on the next open, bringing the old data back.
    for suffix in ("-wal", "-shm"):
        Path(f"{target_db_path}{suffix}").unlink(missing_ok=True)
    shutil.copyfile(str(backup_path), str(target_db_path))
    logger.info("Database restored: '%s' -> '%s'", backup_path, target_db_path)
    return target_db_path


def prune_backups(db_path: Path, keep: int, backup_dir: Optional[Path] = None) -> list[Path]:
    """Delete all but the newest ``keep`` backups and return the deleted paths.

    Only files named by ``create_backup`` count. Other files in the folder stay.
    """
    if keep < 1:
        raise ValueError("keep must be at least 1")
    db_path = Path(db_path)
    target_dir = Path(backup_dir) if backup_dir is not None else default_backup_dir(db_path)
    if not target_dir.is_dir():
        return []

    ours = []
    for candidate in target_dir.glob(f"{db_path.stem}_*.db"):
        stamp = candidate.stem[len(db_path.stem) + 1:]
        try:
            datetime.strptime(stamp, _BACKUP_TIMESTAMP_FORMAT)  # noqa: DTZ007 -- format check only
        except ValueError:
            continue  # not named by create_backup()
        ours.append(candidate)

    ours.sort(key=lambda p: p.name)  # the timestamp sorts by time
    doomed = ours[:-keep]
    for path in doomed:
        path.unlink()
        logger.info("Pruned old backup '%s'", path)
    return doomed