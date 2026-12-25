"""ops/export_db_from_pc.ps1 and ops/import_db_on_laptop.ps1 on a throwaway repository.

Every run passes -SkipTasks: these tests must never touch the real \\AIOS\\ tasks.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[1] / "ops"
POWERSHELL = shutil.which("powershell")

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not POWERSHELL, reason="needs Windows PowerShell")

# Stands in for the real main.py: a real SQLite online backup and one tick line.
FAKE_MAIN = """
import sqlite3, sys
from datetime import datetime, timezone
from pathlib import Path

if sys.argv[1] == "backup":
    if Path("no-backup").exists():
        sys.exit(0)
    Path("data/backups").mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    src = sqlite3.connect("file:data/investment_platform.db?mode=ro", uri=True)
    dst = sqlite3.connect(f"data/backups/investment_platform_{stamp}.db")
    src.backup(dst)
    dst.close()
    src.close()
else:
    print("IDX SCHEDULER TICK  now=test")
"""


def _repo(path: Path) -> Path:
    (path / "data").mkdir(parents=True)
    (path / "main.py").write_text(FAKE_MAIN, encoding="utf-8")
    (path / ".env").write_text("", encoding="utf-8")
    return path


def _wal_db(path: Path, label: str, flushed: int, unflushed: int) -> sqlite3.Connection:
    """A WAL database whose last rows are only in the -wal file while the returned connection is open."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE t (v TEXT)")
    conn.executemany("INSERT INTO t VALUES (?)", [(f"{label}{i}",) for i in range(flushed)])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.executemany("INSERT INTO t VALUES (?)", [(f"{label}{i}",) for i in range(flushed, flushed + unflushed)])
    conn.commit()
    return conn


def _rows(path: Path) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {v for (v,) in conn.execute("SELECT v FROM t")}
    finally:
        conn.close()


def _expected(label: str, count: int) -> set[str]:
    return {f"{label}{i}" for i in range(count)}


def _run(script: Path, repo: Path, *args: object) -> subprocess.CompletedProcess:
    # PSModulePath of a PowerShell 7 parent breaks Get-FileHash in Windows PowerShell.
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "AIOS_REPO", "DB_PATH")}
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
         "-RepoDir", str(repo), "-Python", sys.executable, "-SkipTasks", *map(str, args)],
        capture_output=True, text=True, errors="replace", env=env, timeout=120,
    )


def _error(result: subprocess.CompletedProcess) -> str:
    """stderr on one line: PowerShell wraps its messages at the console width."""
    return " ".join(result.stderr.split())


@pytest.fixture
def handover(tmp_path: Path) -> Path:
    """An export of 130 rows, 30 of them not yet in the .db file itself."""
    pc, out = _repo(tmp_path / "pc"), tmp_path / "handover"
    db = pc / "data" / "investment_platform.db"
    writer = _wal_db(db, "new", flushed=100, unflushed=30)
    try:
        shutil.copy(db, tmp_path / "raw.db")
        result = _run(OPS / "export_db_from_pc.ps1", pc, "-OutDir", out, "-Force")
    finally:
        writer.close()
    assert result.returncode == 0, result.stdout + result.stderr
    assert _rows(tmp_path / "raw.db") == _expected("new", 100)  # a plain copy does lose rows
    return out


def test_rows_still_in_the_wal_file_are_handed_over(handover: Path, tmp_path: Path) -> None:
    laptop = _repo(tmp_path / "laptop")

    result = _run(OPS / "import_db_on_laptop.ps1", laptop, "-From", handover)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "IDX SCHEDULER TICK" in result.stdout
    assert _rows(laptop / "data" / "investment_platform.db") == _expected("new", 130)


def test_import_sets_the_old_database_aside_with_its_wal(handover: Path, tmp_path: Path) -> None:
    laptop = _repo(tmp_path / "laptop")
    db = laptop / "data" / "investment_platform.db"
    # Copied while open, so -wal and -shm stay behind as after a crash.
    writer = _wal_db(tmp_path / "old.db", "old", flushed=5, unflushed=7)
    for suffix in ("", "-wal", "-shm"):
        shutil.copy(f"{tmp_path / 'old.db'}{suffix}", f"{db}{suffix}")
    writer.close()

    result = _run(OPS / "import_db_on_laptop.ps1", laptop, "-From", handover)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _rows(db) == _expected("new", 130)
    kept = sorted(p.name for p in db.parent.glob("*.before-import-*"))
    assert [name[-4:] for name in kept[1:]] == ["-shm", "-wal"] and len(kept) == 3
    assert _rows(db.parent / kept[0]) == _expected("old", 12)


def test_a_damaged_copy_is_refused_and_the_old_database_stays(handover: Path, tmp_path: Path) -> None:
    laptop = _repo(tmp_path / "laptop")
    db = laptop / "data" / "investment_platform.db"
    _wal_db(db, "old", flushed=5, unflushed=0).close()
    copy = handover / "investment_platform.db"
    damaged = bytearray(copy.read_bytes())
    damaged[-1] ^= 0xFF
    copy.write_bytes(damaged)

    result = _run(OPS / "import_db_on_laptop.ps1", laptop, "-From", handover)

    assert result.returncode != 0
    assert "Hash mismatch" in _error(result)
    assert _rows(db) == _expected("old", 5)
    assert not list(db.parent.glob("*.before-import-*"))


def test_export_fails_when_only_an_old_backup_exists(tmp_path: Path) -> None:
    pc, out = _repo(tmp_path / "pc"), tmp_path / "handover"
    (pc / "no-backup").touch()
    (pc / "data" / "backups").mkdir()
    old = pc / "data" / "backups" / "investment_platform_20260101T000000Z.db"
    old.write_bytes(b"old")
    os.utime(old, (1_700_000_000, 1_700_000_000))

    result = _run(OPS / "export_db_from_pc.ps1", pc, "-OutDir", out, "-Force")

    assert result.returncode != 0
    assert "No fresh backup" in _error(result)
    assert not out.exists()


@pytest.mark.parametrize(
    ("utc", "refused"),
    [
        ("2026-12-23T01:00Z", True),
        ("2026-12-23T08:59Z", True),
        ("2026-12-23T09:00Z", False),
        ("2026-12-26T03:00Z", False),
    ],
    ids=["wed-0800-wib", "wed-1559-wib", "wed-1600-wib", "sat-1000-wib"],
)
def test_export_refuses_market_hours(tmp_path: Path, utc: str, refused: bool) -> None:
    pc, out = _repo(tmp_path / "pc"), tmp_path / "handover"
    _wal_db(pc / "data" / "investment_platform.db", "new", flushed=1, unflushed=0).close()
    text = (OPS / "export_db_from_pc.ps1").read_text(encoding="ascii")
    assert "[DateTime]::UtcNow" in text
    script = tmp_path / "export.ps1"
    fixed = f"[DateTime]::Parse('{utc}').ToUniversalTime()"
    script.write_text(text.replace("[DateTime]::UtcNow", fixed), encoding="ascii")

    result = _run(script, pc, "-OutDir", out)

    assert (result.returncode != 0) is refused, result.stdout + result.stderr
    assert ("WIB on a weekday" in _error(result)) is refused
    assert out.exists() is not refused
    assert (pc / "data" / "backups").exists() is not refused


def test_every_ops_script_parses() -> None:
    command = (
        "$bad = 0; Get-ChildItem -LiteralPath $env:OPS_DIR -Recurse -Filter *.ps1 | ForEach-Object { $e = $null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile($_.FullName, [ref]$null, [ref]$e); "
        "Write-Output $_.Name; foreach ($x in $e) { $bad++; Write-Output \"$($_.Name): $x\" } }; exit $bad"
    )
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-Command", command],
        capture_output=True, text=True, errors="replace", env={**os.environ, "OPS_DIR": str(OPS)}, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "register_tasks.ps1" in result.stdout and "export_db_from_pc.ps1" in result.stdout
