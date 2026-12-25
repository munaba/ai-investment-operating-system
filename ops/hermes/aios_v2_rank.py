"""Hermes no-agent wrapper: one `python main.py v2 rank --market <m>` run.

Used by two cron jobs through tiny entry scripts (aios_v2_rank_idx.py,
aios_v2_rank_us.py). The app itself sends the Telegram picks on a new
rebalance; this wrapper only reports.

Output contract (Hermes delivers stdout; exit 1 = failure):
  - the command's summary lines, exit 0   : ranking stored (or already stored)
  - "AIOS v2 <M> ALERT ...", exit 1        : non-zero rc, timeout or traceback
"""
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

# The AIOS checkout this machine runs from (ops/setup_server.ps1 sets AIOS_REPO).
REPO = os.environ.get("AIOS_REPO") or r"F:\My Son"
PY = os.path.join(REPO, ".venv", "Scripts", "python.exe")
STATE_DIR = Path(os.environ.get("AIOS_WRAPPER_DIR") or Path(os.environ["LOCALAPPDATA"]) / "AIOS")
LOG = STATE_DIR / "v2_rank.log"
WIB = timezone(timedelta(hours=7), "WIB")


def run_python(*args: str, timeout: int) -> subprocess.CompletedProcess:
    """Run the checkout's Python and read its output as UTF-8. With the Windows
    default (cp1252) one curly quote in the output lost all of it."""
    return subprocess.run(
        [PY, *args], cwd=REPO, env={**os.environ, "PYTHONPATH": ".", "PYTHONIOENCODING": "utf-8"},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )


def failed_marker(market: str) -> Path:
    """Exists while the last ranking of ``market`` failed; aios_idx_tick.py retries it."""
    return STATE_DIR / f"v2_rank_failed_{market}"


def run(market: str) -> int:
    now = datetime.now(WIB).isoformat(timespec="seconds")
    try:
        p = run_python("main.py", "v2", "rank", "--market", market, timeout=180)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        rc, out, err = -1, "", "timed out after 180s"
    failed = rc != 0 or "Traceback" in out or "Traceback" in err
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{now} market={market} rc={rc} stdout={out[-4000:]!r} stderr={err[-4000:]!r}\n")

    if failed:
        failed_marker(market).touch()
    else:
        failed_marker(market).unlink(missing_ok=True)

    summary = [line for line in out.splitlines() if line.startswith(("V2 RANK", "  "))]
    if failed:
        print(f"AIOS v2 {market.upper()} ALERT rc={rc}")
        for line in (summary or (out + err).splitlines())[-8:]:
            print(line)
        return 1
    print("\n".join(summary) or f"AIOS v2 {market.upper()}: no output")
    return 0
