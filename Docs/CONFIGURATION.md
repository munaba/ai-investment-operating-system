# Configuration

Every setting AIOS reads from the environment, with its real default.
`Tests/test_configuration_documented.py` fails when a variable is missing here
or when a table row names a variable the code no longer reads.

You do not need most of these. Without any setting AIOS runs with the defaults
below. For messages it needs the two Telegram keys.

## Where settings live

- Put settings in a file named `.env` in the repository root, one `NAME=value`
  per line. Start from `.env.example`. Never commit `.env`.
- A real environment variable wins over the same name in `.env`.
- Every command is its own process and reads the settings when it starts. A
  change works from the next command.
- AIOS first looks for `.env` in the folder you run the command from. If there
  is none, python-dotenv searches upwards from the `Core` folder and takes the
  first `.env` it finds. So a checkout nested inside another one (for example a
  git worktree) **uses the parent's `.env`**, with its real keys and database
  settings. To stop that, give the nested checkout its own `.env`. An empty file
  is enough.
- A few variables are not read from `.env`. The tables say so with
  "real environment variable only".

## How values are read

- **Yes/no**: `1`, `true`, `yes`, `on`, `y` or `0`, `false`, `no`, `off`, `n`, in
  upper or lower case. Anything else stops the command with a
  `ConfigurationError`. It is never taken as "no".
- **Numbers**: plain digits with a dot for decimals, such as `5000000` or
  `0.0015`. `5,000,000` and `5.000.000` stop the command. `5.000` is read as
  five, not five thousand. `nan` and `inf` stop the command too.
- **Empty is not the same as missing.** `RISK_MAX_ORDER_VALUE=` with nothing
  after it is an invalid number and stops the command. To use the default,
  delete the line or put `#` in front of it. The tables name the exceptions.
- **Lists**: separate items with commas. Spaces around items are ignored.
- Most settings are read when the application starts, so one bad value stops
  every command that needs the application, not only the related one.

## Telegram

| Variable | Default | What it does |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | none | Token of your bot. Needed to send messages and to read bot commands. Without it, sending fails with a clear error. |
| `TELEGRAM_CHAT_ID` | none | The chat that receives messages. It is also the only chat that may send commands, unless `TELEGRAM_ALLOWED_CHAT_IDS` is set. |
| `TELEGRAM_ALLOWED_CHAT_IDS` | empty | List of chats that may send commands, for example `111111111,222222222`. It **replaces** `TELEGRAM_CHAT_ID` for commands, so include your own chat. If both are empty, every command is refused. |
| `NOTIFICATION_MIN_INTERVAL_SECONDS` | `1800` | Shortest time between two alerts of the same type with different content. Only the calendar alert uses it. `0` turns the limit off. A negative number means the default. An alert with nothing new is never repeated. |

`ops/windows/notify.py`, which sends the result of the Windows scheduled jobs,
reads the two Telegram keys straight from `C:\AIOS\.env`. Real environment
variables do not change it.

## Database and backup

| Variable | Default | What it does |
|---|---|---|
| `DB_PATH` | `data/investment_platform.db` | The SQLite database file. A relative path starts at the folder you run the command from. Do not leave it empty. The dashboard export and the signal evaluation do **not** read it; pass `--db` to `Dashboard/export_snapshot.py`, `Evaluation/signal_evaluation.py` and `Evaluation/v2_evaluation.py` instead. `Dashboard/publish_snapshot.py` always uses the default file. |
| `DB_TIMEOUT` | `30` | Seconds to wait when the database is locked. |
| `DB_JOURNAL_MODE` | `WAL` | SQLite journal mode: `WAL`, `DELETE`, `TRUNCATE`, `PERSIST`, `MEMORY` or `OFF`, in upper case. Any other value fails on connect. |
| `DB_SYNCHRONOUS` | `NORMAL` | SQLite sync level: `OFF`, `NORMAL`, `FULL` or `EXTRA`, in upper case. Any other value fails on connect. |
| `DB_FOREIGN_KEYS` | `true` | Lets SQLite check links between tables. Keep it on. |
| `DB_URI_MODE` | `false` | Treats `DB_PATH` as an SQLite URI. Only useful for a shared in-memory database in tests. |
| `BACKUP_MIRROR_DIR` | empty (off) | A second folder that gets a copy of each backup, for example on another disk. With `backup --keep N` the newest N are kept there too. If the copy fails, the command says so, and the local backup still counts as a success. |

Backups themselves go to a `backups` folder next to the database file.

## Safety switches and risk limits

These apply to every paper order. AIOS has no broker and places no real orders.

| Variable | Default | What it does |
|---|---|---|
| `KILL_SWITCH_ENABLED` | `false` | `true` refuses every order, buy and sell. An invalid value stops the application, so no order gets through. |
| `MARKET_KILL_SWITCH_MARKETS` | empty | `idx` refuses every order, like the switch above. Paper trading knows no other market, so any other name stops the application. |
| `SYMBOL_KILL_SWITCH_SYMBOLS` | empty | List of symbols for which every order is refused, buy and sell. Example: `SYMBOL_KILL_SWITCH_SYMBOLS=BBCA,TLKM`. `BBCA.JK` also halts `BBCA`. A symbol that is not in the AIOS stock list gives a warning at every start, because it may be a typo: check the spelling, only that exact name is blocked. |
| `RISK_MAX_ORDER_VALUE` | `100000000` | Highest value (quantity x price) of one order. An order that closes or reduces a position is always allowed. |
| `RISK_MAX_DAILY_LOSS` | off | Refuses orders that open or enlarge a position once the account's realized loss reaches this amount. Closing or reducing stays allowed. Despite the name it does not look at one day, see below. Empty means off. `0` refuses them as soon as the account has any net realized loss. |
| `RISK_MAX_POSITION_VALUE` | off | Refuses an order when the whole position (held plus ordered, at the order price) would be worth more than this. Closing or reducing stays allowed. Empty means off. `0` refuses every new position. |

Amounts are in rupiah. The default order limit equals the starting balance of the
paper account.

**`RISK_MAX_DAILY_LOSS` adds up all realized profit and loss the account ever
had**, over open and closed positions. It does not reset at midnight. Once the
limit is reached, new exposure stays blocked until realized profit brings the
total back up or you raise the limit.

`python main.py risk-limits set` is something else. It stores limits in the
database for the decision journal, and its daily loss limit does count one day.
It does not change the paper order limits above.

## Paper trading costs and lot size (IDX)

Rates are fractions of the order value: `0.0015` means 0.15%.

| Variable | Default | What it does |
|---|---|---|
| `EXECUTION_BUY_FEE_RATE` | `0.0015` | Broker fee on an IDX buy. |
| `EXECUTION_SELL_FEE_RATE` | `0.0015` | Broker fee on an IDX sell. |
| `EXECUTION_SELL_TAX_RATE` | `0.001` | Tax on an IDX sell. |
| `EXECUTION_LOT_SIZE` | `100` | Shares in one IDX lot. |
| `EXECUTION_SLIPPAGE_ENABLED` | `false` | Not used yet. An invalid value still stops the application. |
| `EXECUTION_SLIPPAGE_RATE` | `0` | Not used yet. An invalid value still stops the application. |
| `EXECUTION_BUYING_POWER_POLICY` | `cash_only` | Not used yet. Orders always check cash. |

## Scheduler and data freshness

| Variable | Default | What it does |
|---|---|---|
| `AIOS_DATA_STALE_AFTER_HOURS` | `24` | `python main.py doctor` reports `BLOCKED` when the newest v2 ranking is older than this. An invalid or empty value means 24. A negative number means 0. |

## IDX holidays

| Variable | Default | What it does |
|---|---|---|
| `IDX_MARKET_HOLIDAYS` | empty | Extra days when IDX is closed, as `YYYY-MM-DD`. Example: `IDX_MARKET_HOLIDAYS=2027-03-17,2027-06-07`. The dates are added to the built-in 2026 and 2027 tables. You cannot remove a built-in date. A date that cannot be read is skipped without a warning. |

A year without any holiday date counts as fully closed, so the scheduler does
nothing. That is the case from 2028 on. One date in this variable opens the whole
year, so add **all** holidays of that year, not just the first.
`Evaluation/run_eval.py` uses only the built-in tables.

## Ranking weights (v1 scan)

These points rank the symbols in `scan`. The v2 ranking does not use them. All
values are whole numbers. The score is recommendation x 10, plus confidence, plus
the evidence points. Changing them makes new rankings impossible to compare with
the recorded ones in [SIGNAL_EVALUATION.md](SIGNAL_EVALUATION.md).

| Variable | Default | What it does |
|---|---|---|
| `RANKING_WEIGHT_RECOMMENDATION_BUY` | `3` | Points for a BUY, times 10. |
| `RANKING_WEIGHT_RECOMMENDATION_WAIT` | `2` | Points for a WAIT, times 10. |
| `RANKING_WEIGHT_RECOMMENDATION_SELL` | `1` | Points for a SELL, times 10. |
| `RANKING_WEIGHT_CONFIDENCE_HIGH` | `3` | Points for high confidence. |
| `RANKING_WEIGHT_CONFIDENCE_MEDIUM` | `2` | Points for medium confidence. |
| `RANKING_WEIGHT_CONFIDENCE_LOW` | `1` | Points for low confidence. |
| `RANKING_WEIGHT_TECHNICAL_BULLISH` | `2` | Points for a rising price trend. |
| `RANKING_WEIGHT_TECHNICAL_NEUTRAL` | `0` | Points for a flat price trend. |
| `RANKING_WEIGHT_TECHNICAL_BEARISH` | `-2` | Points for a falling price trend. |
| `RANKING_WEIGHT_SENTIMENT_POSITIVE` | `2` | Points for good news. |
| `RANKING_WEIGHT_SENTIMENT_NEUTRAL` | `0` | Points for neutral news. |
| `RANKING_WEIGHT_SENTIMENT_NEGATIVE` | `-2` | Points for bad news. |
| `RANKING_WEIGHT_FUNDAMENTAL_VALUATION_UNDERVALUED` | `2` | Points for a cheap share. |
| `RANKING_WEIGHT_FUNDAMENTAL_VALUATION_FAIR` | `0` | Points for a fairly priced share. |
| `RANKING_WEIGHT_FUNDAMENTAL_VALUATION_OVERVALUED` | `-2` | Points for an expensive share. |
| `RANKING_WEIGHT_FUNDAMENTAL_QUALITY_STRONG` | `2` | Points for a strong company. |
| `RANKING_WEIGHT_FUNDAMENTAL_QUALITY_WEAK` | `-2` | Points for a weak company. |

## Product mode

| Variable | Default | What it does |
|---|---|---|
| `AIOS_PRODUCT_MODE` | `decision_copilot` | The only known mode. Only `doctor` reads it, and it reports `BLOCKED` for any other value, also an empty one. No value turns on real trading. |

## Logging

| Variable | Default | What it does |
|---|---|---|
| `AIOS_LOG_LEVEL` | `INFO` | Lowest level shown on the console: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. An unknown or empty value means `INFO`. The file `logs/app.log` always gets everything from `DEBUG` up. |

## Dashboard

| Variable | Default | What it does |
|---|---|---|
| `AIOS_SNAPSHOT_URL` | `snapshot.json` on the `dashboard-data` branch of this repository | Where the dashboard downloads its data. It shows this copy or the local `Dashboard/data/snapshot.json`, whichever is newer. Set it to empty to use only the local file. Real environment variable only. |

## Job wrappers (`ops/`)

| Variable | Default | What it does |
|---|---|---|
| `AIOS_REPO` | `F:\My Son` | The checkout the scheduled jobs run from. `ops/setup_server.ps1` sets it for your Windows user. `ops/windows/run_job.py` always uses `C:\AIOS`. Real environment variable only. |
| `AIOS_WRAPPER_DIR` | `%LOCALAPPDATA%\AIOS` | Folder for the wrapper logs and state files. Real environment variable only. |

`ops/import_db_on_laptop.ps1` also reads `AIOS_REPO`, but its default is the `AIOS`
folder in your user profile. `ops/setup_server.ps1` looks at `HERMES_HOME` to find
the Hermes folder.

## Evaluation

| Variable | Default | What it does |
|---|---|---|
| `AIOS_EVAL_DB_PATH` | `DB_PATH`, then `data/investment_platform.db` | The database that `Evaluation/run_eval.py` reads. It is opened read-only. Set it as a real environment variable: the script reads part of its settings before `.env` is loaded, so with `.env` its checks may use different databases. The same goes for `DB_PATH` in this script. |
