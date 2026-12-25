# Operations

How AIOS runs unattended, and how to move it to another Windows machine.

Exactly one machine runs AIOS at a time: the scheduler writes a local
SQLite database, so two machines would produce two diverging databases.

## What runs where

Three Windows Task Scheduler tasks in the folder `\AIOS\`:

| Task | Schedule (WIB, Mon-Fri) | What it does |
|---|---|---|
| `idx-tick` | every 5 min, 08:00-15:55 | `main.py scheduler idx-tick`; after the session: verified backup and dashboard publish, retried on later ticks if they fail (`hermes/aios_idx_tick.py`) |
| `v2-rank-idx` | 08:30 | `main.py v2 rank --market idx`; picks go to Telegram on a rebalance (`hermes/aios_v2_rank_idx.py`) |
| `v2-rank-us` | 20:45 | same for US stocks, before the US open (`hermes/aios_v2_rank_us.py`) |

- `windows/` is the versioned copy of the job runner. The tasks run
  `run_job.py` from `%LOCALAPPDATA%\AIOS\jobs`, which starts one wrapper
  script and sends whatever it prints to Telegram (`notify.py`). After a
  change in `windows/`, copy the files there again.
- `hermes/*.py` are those wrapper scripts. They are live; only the folder
  name is left over from Hermes, the earlier scheduler, which AIOS no longer
  uses. `hermes/daily_audit_prompt.txt` is a leftover too.
- `9router/` starts the optional local model gateway at logon. Only needed
  with `ACTIVE_PROVIDER=nine_router` in `.env`; the setup does not install it.

`run_job.py`, `notify.py` and `register_tasks.ps1` expect the checkout at
`C:\AIOS`.

## Looking without running jobs

```powershell
python Orchestration/tick_runner.py --dry-run   # date, trading day and session only
python main.py scheduler simulate-day           # a whole day on a temporary copy of the database
```

`main.py scheduler idx-tick` and `tick_runner.py` without `--dry-run` are
real ticks.

## After pulling new code

Run `python main.py doctor`. If it reports pending migrations, run
`python main.py init`.

## Backups

The first tick after the session closes writes a verified backup to
`data\backups` and keeps the newest 14. Set `BACKUP_MIRROR_DIR` in `.env`
(optional) to keep a second copy of each on another disk or a synced folder.

## Moving to another machine

1. On the new machine, install Git and Python 3.14. Then:

   ```powershell
   git clone https://github.com/munaba/ai-investment-operating-system.git C:\AIOS
   powershell -ExecutionPolicy Bypass -File C:\AIOS\ops\setup_server.ps1
   ```

   This creates `.venv`, sets `AIOS_REPO`, copies the job runner and keeps
   the machine awake on AC power with the lid closed. It registers no tasks.
2. Copy `.env` from the old machine to `C:\AIOS` by hand (USB or a password
   manager). Never commit it or paste it into a chat.
3. On the old machine, after 16:00 WIB:

   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\AIOS\ops\export_db_from_pc.ps1 -OutDir E:\aios-handover
   ```

   It disables the `\AIOS\` tasks, waits for a running job to end, takes a
   verified backup and copies that backup with its SHA-256. Do not copy
   `data\investment_platform.db` by hand: its newest rows can still be in
   the `-wal` file next to it.
4. On the new machine:

   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\AIOS\ops\import_db_on_laptop.ps1 -From E:\aios-handover
   ```

   It checks the hash and integrity, keeps an existing database aside, runs
   one tick, and enables the `\AIOS\` tasks if they are already registered.
5. Last step, only if step 4 says there are no tasks yet:

   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\AIOS\ops\windows\register_tasks.ps1
   ```

   The tasks are active at once.
6. Watch one full trading day: `runner.log` in `%LOCALAPPDATA%\AIOS\jobs`,
   `idx_tick.log` and `v2_rank.log` in `%LOCALAPPDATA%\AIOS`, the Telegram
   messages and the dashboard.

To roll back, disable the tasks on the new machine and enable them on the
old one. Rows written on the new machine in the meantime stay there; to take
them along, do the handover in the other direction instead.

```powershell
Get-ScheduledTask -TaskPath '\AIOS\' | Disable-ScheduledTask   # new machine
Get-ScheduledTask -TaskPath '\AIOS\' | Enable-ScheduledTask    # old machine
```

## Keeping a 24/7 laptop healthy

- Keep it on AC power; if the maker's tool offers a battery charge limit
  (60-80%), turn it on.
- The tasks only run while you are logged in. After a Windows Update restart
  nobody logs in, so either enable automatic login (`netplwiz`) or set
  Windows Update active hours to cover 08:00-23:00.
- Prefer a wired network connection.
