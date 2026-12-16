#!/usr/bin/env python3
"""L5 Tick Runner — idempotent scheduler tick CLI.

Usage:
    python Orchestration/tick_runner.py [--dry-run]

Calls idx_daily_scheduler.tick(now) once. With --dry-run, only prints the IDX
calendar state: no application is built, no job runs, nothing is written.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

_PROJ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJ))

from Business.idx_market_calendar import load_idx_market_calendar
from Core.composition_root import build_application


def main() -> int:
    # Parse first: --help or a mistyped flag must never fall through to a real tick.
    parser = argparse.ArgumentParser(description="Run one AIOS IDX scheduler tick.")
    parser.add_argument("--dry-run", action="store_true", help="print calendar state only")
    if parser.parse_args().dry_run:
        now = datetime.now(timezone.utc)
        calendar = load_idx_market_calendar()
        local_date = calendar.local_date(now)
        print("=== AIOS L5 Tick Runner (dry-run: no jobs run) ===")
        print(f"Now (UTC): {now.isoformat()}")
        print(f"  Trading date: {local_date.isoformat()}")
        print(f"  Trading day: {calendar.is_trading_day(local_date)}")
        print(f"  Session: {calendar.session(now)}")
        return 0

    with build_application() as app:
        scheduler = app.idx_daily_scheduler
        now = datetime.now(timezone.utc)

        print("=== AIOS L5 Tick Runner ===")
        print(f"Now (UTC): {now.isoformat()}")

        tick_result = scheduler.tick(now)
        
        print("\nTick result:")
        print(f"  Trading date: {tick_result.trading_date}")
        print(f"  Session: {tick_result.session}")
        print(f"  Jobs scheduled: {len(tick_result.jobs)}")
        for job in tick_result.jobs:
            print(f"    - {job}")
        # reason_no_jobs no longer exists on TickResult
        print("  Reason (if none): N/A")
        
        return 0


if __name__ == "__main__":
    sys.exit(main())
