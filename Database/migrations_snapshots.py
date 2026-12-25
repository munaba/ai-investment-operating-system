"""Table ``ranking_snapshots``: one row per symbol and scan.

Version 34 makes ``(scan_time, symbol)`` unique. It first deletes exact duplicates and
keeps the oldest row. Duplicates that differ stop the migration, so no data is lost.
"""

from __future__ import annotations

from .migrations import Migration

SNAPSHOTS_MIGRATIONS = (
    Migration(
        version=10,
        name="create_ranking_snapshots_table",
        up_statements=[
            """
            CREATE TABLE IF NOT EXISTS ranking_snapshots (
                snapshot_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_time       TEXT NOT NULL,
                symbol          TEXT NOT NULL,
                recommendation  TEXT NOT NULL,
                confidence      TEXT NOT NULL,
                priority        INTEGER NOT NULL,
                rank            INTEGER NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ranking_snapshots_scan_time
            ON ranking_snapshots (scan_time)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ranking_snapshots_symbol
            ON ranking_snapshots (symbol)
            """,
        ],
    ),
    # Adds ``status`` ('success' or 'error'), the score, the analysis text and the error
    # message. The recommendation, confidence, priority and rank become nullable, because
    # a symbol that failed has none of them.
    # SQLite cannot remove a NOT NULL constraint, so the table is rebuilt: rename, create,
    # copy, drop, and create the indexes again.
    Migration(
        version=11,
        name="extend_ranking_snapshots_for_status_and_analysis",
        up_statements=[
            "ALTER TABLE ranking_snapshots RENAME TO ranking_snapshots_v10",
            """
            CREATE TABLE ranking_snapshots (
                snapshot_id           INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_time             TEXT NOT NULL,
                symbol                TEXT NOT NULL,
                status                TEXT NOT NULL DEFAULT 'success',
                recommendation        TEXT,
                confidence            TEXT,
                priority              INTEGER,
                rank                  INTEGER,
                score                 INTEGER,
                score_breakdown_json  TEXT,
                evidence_summary      TEXT,
                error_message         TEXT
            )
            """,
            """
            INSERT INTO ranking_snapshots (
                snapshot_id, scan_time, symbol, status,
                recommendation, confidence, priority, rank,
                score, score_breakdown_json, evidence_summary, error_message
            )
            SELECT
                snapshot_id, scan_time, symbol, 'success',
                recommendation, confidence, priority, rank,
                NULL, NULL, NULL, NULL
            FROM ranking_snapshots_v10
            """,
            "DROP TABLE ranking_snapshots_v10",
            """
            CREATE INDEX IF NOT EXISTS idx_ranking_snapshots_scan_time
            ON ranking_snapshots (scan_time)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ranking_snapshots_symbol
            ON ranking_snapshots (symbol)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ranking_snapshots_status
            ON ranking_snapshots (status)
            """,
        ],
    ),
    Migration(
        version=34,
        name="enforce_unique_scan_time_symbol",
        up_statements=[
            """
            CREATE TEMPORARY TRIGGER IF NOT EXISTS v34_conflict_guard
            BEFORE DELETE ON ranking_snapshots
            WHEN EXISTS (
                SELECT 1 FROM ranking_snapshots r2
                WHERE r2.scan_time = OLD.scan_time
                  AND r2.symbol = OLD.symbol
                  AND r2.snapshot_id <> OLD.snapshot_id
                  AND (
                    r2.status IS NOT OLD.status OR r2.recommendation IS NOT OLD.recommendation
                    OR r2.confidence IS NOT OLD.confidence OR r2.priority IS NOT OLD.priority
                    OR r2.rank IS NOT OLD.rank OR r2.score IS NOT OLD.score
                    OR r2.score_breakdown_json IS NOT OLD.score_breakdown_json
                    OR r2.evidence_summary IS NOT OLD.evidence_summary
                    OR r2.error_message IS NOT OLD.error_message
                  )
            )
            BEGIN
                SELECT RAISE(ABORT, 'v34: conflicting duplicate rows exist for (scan_time,symbol)');
            END
            """,
            """
            DELETE FROM ranking_snapshots
            WHERE snapshot_id NOT IN (
                SELECT MIN(snapshot_id) FROM ranking_snapshots
                GROUP BY scan_time, symbol
            )
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ux_ranking_snapshots_scan_time_symbol
            ON ranking_snapshots (scan_time, symbol)
            """,
            """
            DROP TRIGGER IF EXISTS v34_conflict_guard
            """,
        ],
    ),
)