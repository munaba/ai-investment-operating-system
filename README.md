# AIOS — AI Investment Operating System

> Evidence-led decision support for the Indonesian stock market (IDX) — no broker, no auto-trading, human always decides.

AIOS is a personal decision-support agent for IDX stock analysis. It assembles evidence with timestamps, applies risk gates, and surfaces a conditional trade plan only when the evidence check returns `SUCCESS`; every other state is an explicit non-action. A human is always the final decision-maker.

## Disclaimer

AIOS is a personal research and learning project. It is not a broker, not an autonomous trading bot, and not financial advice. It never submits live orders, and nothing in this repository recommends buying or selling any security. Use at your own risk.

## What it does

- **Evidence first** — every brief carries sources and timestamps; missing or stale inputs yield `NO_TRADE`, `DATA_STALE`, or `INSUFFICIENT_DATA`
- **Risk gates** — position, loss, and window checks before any plan forms
- **Paper trading** — explicit journal entries only; no auto-execution
- **Trend ranking** — a pre-registered rule (v2/v3) ranks IDX and US stocks every trading day and is judged on live outcomes
- **Fail-closed** — scheduler, market-data and DB failures surface in the audit trail, never as a trade

## Quick Start

### Prerequisites

- Python 3.14 (tested)
- SQLite

### Install

```bash
git clone https://github.com/munaba/ai-investment-operating-system.git
cd ai-investment-operating-system

python -m venv .venv
.venv\Scripts\activate        # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt

cp .env.example .env          # Windows cmd: copy .env.example .env
# optional: Telegram keys and paper trading costs (all settings: Docs/CONFIGURATION.md)
```

### Database

```bash
python main.py init      # applies every pending migration (all 21 domains, in version order)
python main.py doctor    # read-only check: environment, database, migrations, data freshness
```

`init` reads the canonical list in `Database/migration_registry.py`; a test fails if a
`Database/migrations_*.py` module is ever left out of it. `main.py init` is the only
migration entry point.

### Deployment order

- **Back up the DB first** — `python main.py backup` (SQLite online backup API, read-only source, integrity-checked). `python main.py backup --keep 14` also deletes all but the newest 14 backups in `data/backups/`; the scheduled job runs that after each trading day's closing review.
- Run `python main.py init` before any scan, then confirm with `python main.py doctor`.
- Migrate the DB first, then deploy new code.
- No auto-migration at startup — the operator runs migrations manually.
- Details: [Docs/DEPLOYMENT.md](Docs/DEPLOYMENT.md).

### Run

```bash
python main.py                                    # lists every command
python main.py v2 rank --market idx               # the live ranking (also: --market us)
python main.py scan                               # rank the watchlist with the retired v1 rules
python main.py paper buy BBCA --allocation 0.05   # simulated IDX order, needs a scan first
```

AIOS no longer contains an AI chat, chart reading or paper trading for US stocks,
forex and crypto. They were removed in December 2026 because nothing used them.

### Dashboard (Streamlit, read-only)

The dashboard never touches the live database. A small exporter reads it in SQLite
read-only mode and writes `Dashboard/data/snapshot.json`; the Streamlit app only reads
that file, so it can be hosted publicly (e.g. Streamlit Community Cloud with main file
`Dashboard/streamlit_app.py`).

```bash
python Dashboard/export_snapshot.py               # refresh the snapshot (AIOS venv)

python -m venv .venv-dashboard                    # separate, lightweight venv
.venv-dashboard\Scripts\activate
pip install -r Dashboard/requirements.txt
streamlit run Dashboard/streamlit_app.py          # http://localhost:8501
```

Pages: overview (v2/v3 picks first), v2/v3 picks, v1 scans (retired), stock detail, v1 track record, decision briefs, paper trading, system health.
Telegram state, raw audit payloads, free-text operator feedback and the operator's own risk limits, journal and position sizes are never exported.

## Testing

```bash
pip install -r requirements-dev.txt
PYTHONPATH=. python -m pytest -q          # unit tests and scenario scripts
```

`hypothesis` is also required by `Evaluation/run_eval.py` (property-based L2 checks). PowerShell: `$env:PYTHONPATH="."; python -m pytest -q`.

Tests never write to the live database: `Tests/conftest.py` points `DB_PATH` at a temporary file, and the few tests that read `data/investment_platform.db` open it read-only (and are skipped when it is absent).

`Tests/` also holds about 110 standalone scenario scripts (no `def test_`); `Tests/conftest.py` runs them as pytest items with `-m script` (each gets a private migrated DB, about a minute; `-m "not script"` for quick runs). To run one by hand from the repo root with `PYTHONPATH=.` and `DB_PATH` pointing at a scratch database.

Dashboard smoke test (dashboard venv): `python -m pytest Dashboard/test_dashboard.py -q`.

## Market calendar coverage

The IDX calendar covers **2026 and 2027** (`Business/idx_market_calendar.py`, from the SKB 3 Menteri and BEI circular; 241 trading days in 2027). Before 2028-01-01, add `IDX_NATIONAL_HOLIDAYS_2028` from official sources only (BEI, SKB 3 Menteri). Do not fabricate holiday dates.

The scheduler is **fail-closed** for uncovered years: `is_trading_day()` returns `False` for a year without any holiday date. `IDX_MARKET_HOLIDAYS` (comma-separated `YYYY-MM-DD`) adds dates, and one date is enough to open that whole year, so only use it with the full official list. An alert fires once per uncovered year.

## Evaluation

Signal quality is judged by a pre-registered test ([Docs/SIGNAL_EVALUATION.md](Docs/SIGNAL_EVALUATION.md)): do BUY signals beat the equal-weight watchlist over the next five trading days? Rules were fixed on 2026-11-24, before the automated scans produced any outcome. **The v1 scanner failed this test** (snapshot of 2026-12-23: 71 completed BUY signals, 47.9% beat the watchlist, mean excess +0.14%), so its scheduled scans were retired in December 2026. The v2/v3 verdicts are still open. Run `python Evaluation/signal_evaluation.py`; results also appear on the dashboard's *Signal track record* page.

The evaluation harness checks the data, the paper trading engines and the scheduler; see `Evaluation/README.md`.

## Architecture

| Folder | Role |
|--------|------|
| `Core/` | Wiring, bootstrap, config, doctor |
| `Business/` | v2 model, paper trading, risk rules, calendars |
| `Orchestration/` | v1 scan, market data tools, scheduler, Telegram commands |
| `Services/` | Decision brief, journal, notifications |
| `Repository/` | Persistence layer |
| `Database/` | DB manager |
| `Tests/` | pytest suite and standalone gate scripts |
| `Evaluation/` | Signal tests, research, engine checks |
| `Dashboard/` | Read-only Streamlit dashboard and snapshot exporter |

Scheduler details: [Docs/SCHEDULER.md](Docs/SCHEDULER.md).

## Engineering notes

- 340+ pytest tests plus about 110 scenario scripts run as pytest items (`-m script`; CI runs them in parallel on Windows)
- Credentials are redacted from stored error text (`Core/redaction.py`); the public dashboard export uses a column allowlist
- Global test for migration-version uniqueness (caught a version collision)
- Migration registry completeness test (caught `init` skipping 10 of 20 domains)
- v34: guarded unique index on ranking_snapshots (scan_time, symbol); clear RepositoryError if the index is missing
- Retry classifier rebuilt as an allowlist (27 tests; 21 fail on the old logic)
- Deterministic evaluation harness; insufficient data reports DATA_TIDAK_CUKUP instead of a false pass
- CLI commands use `with build_application()` so connections are closed

## Development

AIOS was architected and directed by Nabil, with implementation carried out through AI-assisted engineering, using Claude, ChatGPT, and an autonomous coding agent (Hermes) across iterative phases. Nabil defined the system architecture, risk policies, and decision-flow requirements, broke them into tasks for the AI agents, and reviewed and tested each output.

This is an AI-directed development workflow, not a claim that every line was written by hand without assistance.

- **Phases A–G**: complete (scanner, analysis, paper trading, notifications)
- **Phase H**: sustained-use review (observation windows, evidence assembly)
- **Signals**: v2 (rank by close / SMA200 - 1, top 5, 20-day hold) and v3 (top 10 of the same ranking) are live for IDX and US, pre-registered in `Docs/SIGNAL_EVALUATION.md`; v1 failed its test and is retired. First v2/v3 outcomes ~late Dec 2026; no edge is claimed until the pre-registered verdicts exist.
- **Removed** (December 2026, unused): AI chat and agents, chart reading, decision copilot, paper trading for US stocks, forex and crypto

## Author

Muhammad Nabil Baihaqi - GitHub: github.com/munaba - LinkedIn: linkedin.com/in/muhammad-nabil-baihaqi-munaba - Email: munaba1006@gmail.com

## License

MIT — see [LICENSE](LICENSE).
