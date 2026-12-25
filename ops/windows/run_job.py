"""Windows Task Scheduler runner: python run_job.py <script in C:\\AIOS\\ops\\hermes>.

Same contract Hermes had: anything the script prints is the notification
(here: sent to Telegram), silence means nothing to report, exit code kept.
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from notify import send

REPO = r"C:\AIOS"
LOG = Path(__file__).resolve().parent / "runner.log"


def main(script):
    env = {**os.environ, "AIOS_REPO": REPO, "PYTHONIOENCODING": "utf-8"}
    try:
        p = subprocess.run(
            [REPO + r"\.venv\Scripts\python.exe", REPO + "\\ops\\hermes\\" + script],
            cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=700,
            creationflags=subprocess.CREATE_NO_WINDOW,  # no console flashing every 5 minutes
        )
        rc, text = p.returncode, p.stdout.strip()
        if rc != 0 and not text:
            tail = "\n".join(p.stderr.strip().splitlines()[-8:])
            text = f"AIOS {script} ALERT rc={rc}\n{tail}"
    except subprocess.TimeoutExpired:
        rc, text = 1, f"AIOS {script} ALERT: timed out"
    sent = send(text) if text else None
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')} {script} rc={rc} telegram={sent}\n")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
