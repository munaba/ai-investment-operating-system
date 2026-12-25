"""One run of the Windows task ``idx-tick`` (every 5 minutes on weekdays).

1. ``main.py scheduler idx-tick``: is today a trading day, and does the
   calendar know this year?
2. Rerun a v2 ranking that failed, once an hour until it succeeds.
3. Back up the database and publish the dashboard once the session has closed,
   or on the next working day if the laptop was off at the close.

Whatever this prints goes to Telegram: nothing when nothing happened, the
result of step 2 or 3, or an ALERT with exit code 1.
"""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aios_v2_rank  # noqa: E402

# The AIOS checkout this machine runs from (ops/setup_server.ps1 sets AIOS_REPO).
REPO = os.environ.get("AIOS_REPO") or r"F:\My Son"
PY = os.path.join(REPO, ".venv", "Scripts", "python.exe")
PUBLISH_SCRIPT = Path(REPO) / "Dashboard" / "publish_snapshot.py"
STATE_DIR = Path(os.environ.get("AIOS_WRAPPER_DIR") or Path(os.environ["LOCALAPPDATA"]) / "AIOS")
LOG = STATE_DIR / "idx_tick.log"
OLD = STATE_DIR / "idx_tick.log.old"
STATE = STATE_DIR / "idx_tick_state.json"
MAX_LOG = 5 * 1024 * 1024
MAX_FIELD = 20000

# WIB is UTC+7 all year (no DST); a fixed offset avoids needing tzdata on Windows.
WIB = timezone(timedelta(hours=7), "WIB")

# The backup and the published dashboard wait for this (IDX session 2 close).
SESSION_CLOSE = time(15, 49)

TICK_RE = re.compile(r"^IDX SCHEDULER TICK\s.*\btrading_day=(True|False)\s*$", re.MULTILINE)


def now_wib():
    return datetime.now(WIB)


def run_tick():
    try:
        p = aios_v2_rank.run_python("main.py", "scheduler", "idx-tick", timeout=240)
    except subprocess.TimeoutExpired:
        return -1, "", "timed out after 240s"
    return p.returncode, p.stdout, p.stderr


def publish_snapshot():
    """Run Dashboard/publish_snapshot.py; returns (ok, output)."""
    if not PUBLISH_SCRIPT.is_file():
        return True, "publish skipped: Dashboard/publish_snapshot.py not present"
    try:
        p = aios_v2_rank.run_python(str(PUBLISH_SCRIPT), timeout=180)
    except subprocess.TimeoutExpired:
        return False, "publish timed out after 180s"
    return p.returncode == 0, (p.stdout + p.stderr).strip()


BACKUP_KEEP = 14  # daily backups kept in data\backups


def backup_db():
    """Run `main.py backup --keep N` (verified backup + retention); returns (ok, output)."""
    try:
        p = aios_v2_rank.run_python("main.py", "backup", "--keep", str(BACKUP_KEEP), timeout=180)
    except subprocess.TimeoutExpired:
        return False, "backup timed out after 180s"
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def write_log(now, text):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if LOG.exists() and LOG.stat().st_size > MAX_LOG:
        os.replace(LOG, OLD)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{now.isoformat(timespec='seconds')} {text}\n")


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state), encoding="utf-8")


def once_per_day(key, today):
    """True the first time `key` is seen on `today` (local date)."""
    state = load_state()
    if state.get(key) == today:
        return False
    state[key] = today
    save_state(state)
    return True


def alert(summary, out, err):
    print(f"AIOS idx-tick ALERT: {summary}")
    for line in (out.splitlines() + err.splitlines())[-10:]:
        print(line)
    return 1


def closing_date(now):
    """The latest weekday whose session has closed. The backup and the
    published dashboard should cover it (a holiday just gets an extra one)."""
    day = now.date()
    if now.timetz().replace(tzinfo=None) < SESSION_CLOSE:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def closing_steps(now, steps, quiet=False):
    """Run each step that has not covered `closing_date` yet; a failed one is
    tried again on the next tick and alerts once a day. `quiet`: do not report
    success (the exchange is closed today)."""
    due, rc = closing_date(now), 0
    for name, step in steps:
        if load_state().get(f"{name}_done", "") >= due:
            continue
        ok, output = step()
        write_log(now, f"{name.upper()} ok={ok} {output[-MAX_FIELD:]!r}")
        if ok:
            state = load_state()
            state[f"{name}_done"] = due
            save_state(state)
            if not quiet:
                print(f"AIOS {name}: {output.splitlines()[-1] if output else 'done'}")
        elif once_per_day(f"{name}_failed", now.date().isoformat()):
            rc = alert(f"{name} for {due} failed (will retry next tick)", output, "")
    return rc


def retry_rankings(now, rank=aios_v2_rank.run):
    """Rerun failed v2 rankings: Yahoo sometimes fills the last session hours
    late, and a ranking missed on a rebalance day moves the rebalance."""
    if now.minute >= 5:  # first tick of the hour only
        return
    for market in ("idx", "us"):
        if not aios_v2_rank.failed_marker(market).exists():
            continue
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = rank(market)
        if rc == 0:  # the failure itself was already reported
            print(f"AIOS v2 {market.upper()} retry succeeded\n{out.getvalue().strip()}")


def main(now=None, tick=run_tick, publish=publish_snapshot, backup=backup_db, rank=aios_v2_rank.run):
    now = now or now_wib()
    rc, trading_day = report_tick(now, tick)
    retry_rankings(now, rank)
    return max(rc, closing_steps(now, (("backup", backup), ("publish", publish)), quiet=not trading_day))


def report_tick(now, tick):
    """Run one tick; returns (exit code, False if the exchange is closed today)."""
    rc, out, err = tick()
    write_log(now, f"rc={rc} stdout={out[-MAX_FIELD:]!r} stderr={err[-MAX_FIELD:]!r}")

    seen = TICK_RE.search(out)
    if rc != 0:
        return alert(f"rc={rc}", out, err), True
    if "Traceback" in err or "Traceback" in out:
        return alert("Traceback in output", out, err), True
    if not seen:
        return alert("unrecognised idx-tick output", out, err), True
    return 0, seen[1] == "True"


if __name__ == "__main__":
    sys.exit(main())
