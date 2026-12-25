"""
Pytest fixtures for Tests/.

- `fx`: returns the `Fixtures` dataclass instance from `E2e_test.setup_fixtures()`.
        8 tests in `E2e_test.py` consume this fixture.

- `services`: returns the `services` dict built in
        `integration_test.test_instantiation_and_health_checks()` (which already
        returns the dict it builds). 2 tests in `integration_test.py` consume
        this fixture.

- `cleanup_db_connections` (session-scoped, autouse): at session end,
  calls ``DatabaseManager.close_all()`` / ``SQLiteDatabase.close_all()`` on a
  real instance backed by ``DatabaseConfig.from_env()`` to close every tracked
  connection and detach leak-detection finalizers. Does not call
  ``build_application()``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Before any AIOS import: python-dotenv searches parent folders, so a checkout
# below C:\AIOS (every worktree) would pick up the live .env, and a test could
# send real Telegram messages or use the paid AI key. Without any .env a local
# run also has the same settings as CI.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
for _secret in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GEMINI_API_KEY"):
    os.environ[_secret] = ""

import pytest

from Database.sqlite_database import SQLiteDatabase, close_all_instances
from Tests.E2e_test import setup_fixtures
from Tests.integration_test import test_instantiation_and_health_checks


# --------------------------------------------------------------------------
# Script-style tests
#
# Most files in Tests/ are scenario scripts with a main() and no test_*
# functions, so plain pytest collected nothing from them. Each one now
# becomes a single "script" item that runs the file in its own process
# (they keep module-level counters) with DB_PATH pointing at a private copy
# of a fully migrated template database -- never the live database -- and
# UTF-8 output. Skip them for a quick run with:  pytest -m "not script"
# --------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent
_HAS_TEST_FUNCTION = re.compile(r"^\s*def test_", re.MULTILINE)
_SCRIPT_TIMEOUT_SECONDS = 300  # the slowest script needs about 60 s
_template_db: Path | None = None


def _migrated_template() -> Path:
    global _template_db
    if _template_db is None:
        from Database.database_config import DatabaseConfig
        from Database.migration_registry import all_migrations
        from Database.migrations import MigrationRunner

        path = Path(tempfile.mkdtemp(prefix="aios_script_tests_")) / "template.db"
        db = SQLiteDatabase(DatabaseConfig(db_path=path))
        db.connect()
        MigrationRunner(db).apply([migration for migration, _domain in all_migrations()])
        db.disconnect()
        _template_db = path
    return _template_db


def pytest_configure(config):
    config.addinivalue_line("markers", "script: a scenario script run in its own process")


def pytest_collect_file(file_path, parent):
    if (
        file_path.suffix == ".py"
        and file_path.name.startswith("test_")
        and file_path.parent == Path(__file__).resolve().parent
    ):
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        if not _HAS_TEST_FUNCTION.search(text) and "__main__" in text:
            return ScriptFile.from_parent(parent, path=file_path)
    return None


class ScriptFailure(Exception):
    pass


def run_bounded(args: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> tuple[int, str]:
    """Run ``args`` and return (exit code, combined output); kill it and all
    its children at ``timeout``.

    ``subprocess.run(capture_output=True, timeout=...)`` kills only the direct
    child and then waits for its pipes, which a grandchild keeps open: on
    2026-12-21 and 2026-12-23 one script held CI until the 45-minute job limit.
    """
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
            proc.kill()
            proc.wait()
            code = None
        out.seek(0)
        text = out.read().decode("utf-8", errors="replace")
    if code is None:
        raise ScriptFailure(f"timed out after {timeout:g}s\n" + "\n".join(text.strip().splitlines()[-25:]))
    return code, text


class ScriptFile(pytest.File):
    def collect(self):
        yield ScriptItem.from_parent(self, name="script")


class ScriptItem(pytest.Item):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.add_marker("script")

    def runtest(self):
        with tempfile.TemporaryDirectory(prefix="aios_script_") as tmp:
            db = Path(tmp) / "script.db"
            shutil.copyfile(_migrated_template(), db)
            env = {**os.environ, "DB_PATH": str(db), "PYTHONIOENCODING": "utf-8",
                   "PYTHONPATH": str(_REPO_ROOT)}
            code, output = run_bounded([sys.executable, str(self.path)], cwd=_REPO_ROOT, env=env,
                                       timeout=_SCRIPT_TIMEOUT_SECONDS)
        if code != 0:
            tail = "\n".join(output.strip().splitlines()[-25:])
            raise ScriptFailure(f"exit code {code}\n{tail}")

    def repr_failure(self, excinfo):
        if isinstance(excinfo.value, ScriptFailure):
            return f"{self.path.name} failed: {excinfo.value}"
        return super().repr_failure(excinfo)

    def reportinfo(self):
        return self.path, None, f"script: {self.path.name}"


@pytest.fixture(autouse=True)
def isolate_default_db_path(tmp_path, monkeypatch):
    """Point DB_PATH at a per-test temp file.

    Without this, any test that calls ``build_application()`` or
    ``DatabaseConfig.from_env()`` opens (and, if missing, creates) the live
    ``data/investment_platform.db``. Tests that deliberately read the live DB
    use an explicit path and open it read-only.
    """
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_default.db"))


def soft_check_guard(module):
    """Fail a test that moved its module's FAIL counter.

    Some files define ``test_*`` functions around a ``check()`` that only counts
    failures, so under pytest they passed even when a check failed.
    """

    def failures():
        return sum(getattr(module, name, 0) for name in ("FAIL", "_FAIL"))

    before = failures()
    yield
    assert failures() == before, "check() recorded a failure; see the FAIL lines in captured stdout"


@pytest.fixture(autouse=True)
def fail_on_soft_check(request):
    yield from soft_check_guard(request.module)


@pytest.fixture(scope="session", autouse=True)
def cleanup_db_connections():
    """Session end teardown: close all tracked DB connections.

    Closes every connection tracked by any :class:`SQLiteDatabase` instance
    created during the session (test and production code paths alike), and
    detaches their leak-detection finalizers so ``_reclaim_leaked_connection``
    cannot fire at interpreter shutdown.
    """
    yield
    close_all_instances()


@pytest.fixture(name="fx")
def fx():
    """Wrap E2e_test.setup_fixtures() — registers providers/tools/services."""
    return setup_fixtures()


@pytest.fixture(name="services")
def services():
    """Wrap integration_test.test_instantiation_and_health_checks() — instantiates
    StockService / ChartService / NewsService / BacktestService / NotificationService
    and returns the dict consumed by test_chain_success_path and test_fail_paths.
    """
    return test_instantiation_and_health_checks()
