"""A commit that fails must not leave the connection in a transaction."""
from __future__ import annotations

import pytest

from Core.exceptions import DatabaseError
from Database.database_config import DatabaseConfig
from Database.session import transaction
from Database.sqlite_database import SQLiteDatabase


def test_a_failed_commit_does_not_block_the_next_transaction(tmp_path) -> None:
    db = SQLiteDatabase(DatabaseConfig(db_path=tmp_path / "x.db"))
    db.connect()
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE child (id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED)")
        with pytest.raises(DatabaseError, match="commit"):  # checked at COMMIT, so the commit itself fails
            with transaction(db) as session:
                session.execute("INSERT INTO child VALUES (7)")
        with transaction(db) as session:
            session.execute("INSERT INTO parent VALUES (1)")
        assert db.execute("SELECT count(*) AS n FROM child").rows[0]["n"] == 0
        assert db.execute("SELECT count(*) AS n FROM parent").rows[0]["n"] == 1
    finally:
        db.disconnect()
