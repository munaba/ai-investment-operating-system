# Signal evaluation (pre-registered)

Registered: **2026-11-24**, before any signal from the automated scheduler
(first automated trading day) had an outcome. The rules below are fixed.
Changing them later requires a new, dated section that explains why, and the
official verdict must keep reporting results under the original rules.

Implementation: `Evaluation/signal_evaluation.py` (tests:
`Tests/test_signal_evaluation.py`).

## Question

Do AIOS `BUY` recommendations pick IDX watchlist stocks that outperform the
rest of the watchlist over the following week?

## Definitions

| Term | Rule |
|---|---|
| Signal | One `ranking_snapshots` row with `status = 'success'` and a recommendation of `BUY`, `WAIT` or `SELL`. |
| One signal per stock per day | The scheduler scans every 5 minutes during the session, so only the **first** successful scan of a symbol on a given WIB calendar date counts. Later scans that day are ignored. |
| Entry | Closing price on the **first trading day after** the scan date (WIB). Using the next close avoids look-ahead when the scan ran during or after that day's session. |
| Exit | Closing price **5 trading days after entry**. Trading days are the dates on which the symbol has a daily bar. Only fully closed sessions count: a bar dated today (WIB) is ignored, because it is a live quote until the closing auction ends. |
| Forward return | `exit / entry - 1`. Prices are daily closes from Yahoo Finance (`<SYMBOL>.JK`, auto-adjusted). |
| Benchmark | Equal-weight mean forward return of **every watchlist symbol** over the same entry and exit dates. |
| Excess return | Forward return minus benchmark. |
| Hit | `BUY`: excess > 0. `SELL`: excess < 0. `WAIT` has no hit definition. |
| Pending | A signal whose exit date has not happened yet. Not counted. |

## Verdict (BUY only)

| Condition | Verdict |
|---|---|
| Fewer than **30** completed `BUY` signals | `DATA_TIDAK_CUKUP` |
| Mean excess return > 0 **and** hit rate > 50% | `PASS` |
| Otherwise | `FAIL` |

`WAIT` and `SELL` are reported (count, mean return, mean excess, SELL hit
rate) but have no pass/fail verdict.

## In-sample vs. out-of-sample

Only signals dated **on or after 2026-11-24** count toward the official
verdict. Earlier scans (August to November 2026) are shown separately as
*exploratory*: they were generated while the system was still being built,
partly from manual and test runs.

## Known limitations

- **Survivorship and selection:** the watchlist is hand-picked large caps; a
  win against this benchmark says nothing about the wider market.
- **No costs:** fees, taxes and slippage are not deducted.
- **Small, correlated sample:** signals on the same day share market moves,
  so 30 signals is a minimum, not proof. Treat a `PASS` as "worth a longer
  look", not as an edge.
- **Data source:** Yahoo Finance bars can be missing or revised; a symbol
  without both an entry and an exit close is left pending.

## 2026-11-24 addendum: diagnostics and a proposed v2 (rules above unchanged)

`Evaluation/signal_diagnostics.py` (tests: `Tests/test_signal_diagnostics.py`)
breaks the scored signals down by confidence, score tercile and score factor.
It is exploratory only: it never feeds the official verdict.

First run on the exploratory sample (53 completed signals, August to November
2026, prices up to 2026-11-23):

| Finding | Evidence |
|---|---|
| News sentiment never votes | 222 of 225 successful scans record `news=neutral`; the sentiment factor is 0 in every row. The Yahoo news endpoint fails for `.JK` tickers, `MarketNewsTool` turns zero headlines into `neutral`, and missing data is therefore counted as neutral evidence. |
| The effective rule is two-factor | With news stuck at neutral, BUY means "price trend bullish and valuation undervalued". 71% of scans are BUY, and HIGH confidence (3 of 3 votes) is practically unreachable. |
| The score mostly restates the label | The recommendation weight contributes 10 to 30 of a 11 to 38 range. |
| Nothing predicts excess return yet | Every Spearman correlation with excess return is below 0.2 (score +0.10, valuation +0.17); higher-score tercile +0.37% vs. -0.25% mean excess, both near a coin flip. Too small to act on. |

Proposed v2 (not deployed):

1. Report missing news as `unavailable`, not `neutral`, and decide on the two
   axes that have data, saying so in the evidence; or restore a working news
   source (an Indonesian-language source, since the keyword lexicon is
   English) before news is allowed to vote.
2. Make BUY selective: require a minimum score margin or rank cut-off instead
   of firing on most of the watchlist.
3. Scale the score to its stated 0 to 100 range so the dashboard's score bars
   mean something.

Deployment rule: v2 changes which signals exist, so it cannot be mixed into
the v1 sample. Either v1 runs to its verdict first, or v1 is closed with
zero completed official signals and the test is re-registered for v2 with a
new date in a new section. Both choices are recorded here when made.

### Backtest of candidate price rules (2026-11-24, exploratory)

`Evaluation/backtest_rules.py` (tests: `Tests/test_backtest_rules.py`) scores
simple price rules on five years of Yahoo daily closes with the outcome
definition above (entry next close, excess vs. the equal-weight universe).
The first 70% of the history is used to compare rules; the last 30%
(2025-05-29 to 2026-11-23) is a holdout. Valuation and news cannot be
backtested this way: Yahoo only gives today's PE.

| Universe, holding period | Result |
|---|---|
| Watchlist (11, six of them banks), 5 days | No rule has an edge. The v1 price input ("price above the previous close") is -0.05% / -0.04% mean excess; every rule has non-overlapping \|t\| < 1. |
| 40 liquid IDX stocks, 5 days | Still nothing significant. Top-3 by 60-day momentum is positive in both periods (+0.34% / +0.21%, t 0.8 / 0.5). Buying the 5-day losers is clearly worse in the holdout (-0.91%, t -3.1). |
| 40 liquid IDX stocks, 20 days | Top-3 by 60-day momentum: +1.64% selection / +1.63% holdout mean excess per 20 days, t 1.0 / 1.2, hit rate about 50% (gains come from a few large winners). The only rule consistent across both periods. |

Reading: the v1 price input carries no information, and at a five-day
horizon no simple price rule does better. Medium-term momentum over a
monthly holding period is the one direction worth a longer look. It is not
proven: t is about 1, six rules were tried, and the 40-stock list is today's
liquid names (survivorship bias in its favour). A v2 built on it would need
its own pre-registration, probably with a 20-day horizon.

### Factor research for v2 (2026-11-24, exploratory)

`Evaluation/factor_research.py` (tests: `Tests/test_factor_research.py`)
ranks 59 liquid IDX stocks on nine factors (momentum, residual momentum,
52-week high, trend, low volatility, reversal, liquidity, and a v1-like
1-day return), buys the top 5 at the next close every 20 trading days,
holds 20 days and charges 0.4% round trip on changed names. Seven years of
Yahoo data; rebalances from 2020-12 to 2024-12 are the selection period,
2025-01 to 2026-10 the holdout. Candidates: single factors, a composite
fixed from published evidence, an IC-weighted composite whose weights come
only from earlier outcomes, and a ridge regression retrained each period on
earlier outcomes (a small stand-in for Qlib's Alpha158 + LightGBM).

Net excess per 20-day period, selection / holdout, in four configurations
(top 5 / hold 20, top 10, hold 10, top 3):

| Logic | Holdout results | Note |
|---|---|---|
| IC-weighted walk-forward | +1.08%, +0.90%, +0.31%, +0.61% | The only logic positive in every holdout (and every selection period). Holdout hit rate 60-64%. t below 1.1 everywhere. |
| Ridge walk-forward | -1.26%, -0.66%, -1.38%, -1.79% | Strong in selection, negative in every holdout: overfitting. |
| v1-like (1-day return) | -2.36%, -1.81%, +0.11%, -2.70% | Buying yesterday's risers loses to the universe. |
| "Best on selection" | evidence composite, residual momentum, momentum 120d skip 20 | The selection winner changes with the configuration, and two of them were negative in some holdouts. |

Reading: picking the best backtest is unreliable here; an adaptive
weighting learned only from past outcomes held up best. That was noticed
after looking at the holdouts, so it is a hypothesis, not a result. A v2
based on it (IC-weighted, top 5, 20-day hold; `--today` prints current
picks) must be pre-registered and judged on live signals like v1.
Survivorship bias (today's liquid names) and the IDX cost estimate are the
main known distortions.

### Robustness over every rebalance schedule (2026-11-24)

A single 20-day schedule turned out to be fragile: shifting the rebalance
dates by two sessions moved the IC-weighted composite's IDX holdout from
+1.08% to +0.27% per period. `factor_research.py --robust` therefore runs
each logic on all 20 possible schedules (top 5, hold 20, net of costs:
IDX 0.4%, US 0.1% round trip). Mean net excess per period, and the number
of schedules that were positive:

| Logic | IDX selection | IDX holdout | US selection | US holdout |
|---|---|---|---|---|
| Trend vs. 200-day average | +1.94% (20/20) | +1.17% (18/20) | +0.19% (17/20) | +2.31% (19/20) |
| Momentum 60 days | +1.28% (20/20) | +0.97% (20/20) | 0.00% (10/20) | +1.00% (15/20) |
| IC-weighted composite | +1.61% (20/20) | +0.54% (16/20) | -0.19% (9/20) | +0.23% (12/20) |
| Evidence composite | +2.29% (20/20) | -0.84% (2/20) | -0.29% (5/20) | +0.21% (11/20) |
| v1-like 1-day return | -0.29% (8/20) | -0.20% (8/20) | +0.14% (12/20) | +0.76% (16/20) |

Selection criterion, using selection periods only: positive on at least 85%
of schedules in both markets. Only the trend rule passes (IDX 20/20, US
17/20); its holdouts agree (18/20, 19/20). The best-looking selection
result (evidence composite) collapses in the holdout, the usual sign of a
lucky fit. Honest caveat: several holdouts were viewed earlier the same
day before this criterion was written down, and both universes are
today's liquid names (survivorship bias favours trend and momentum,
strongly so for US large caps).

## v2 registration (2026-11-24, before any v2 signal was stored)

These rules are fixed. Changing them requires a new, dated section; v2
results keep being reported under these rules.

| Item | Rule |
|---|---|
| Model | `Business/factor_model.py`, `MODEL_VERSION = "v2.0"`. Score = close / 200-day simple moving average - 1 on the signal date. |
| Universe | `IDX.universe` (59 liquid IDX stocks) and `US.universe` (100 large US stocks; 99 returned data on 2026-11-24) as committed with this section. A stock needs 252 completed sessions of closes to be ranked. |
| Signal date | The last completed session before the run date in the market's own time zone (`python main.py v2 rank --market idx\|us`). Scheduled runs: IDX about 08:30 WIB, US about 20:45 WIB, Monday to Friday. |
| Rebalance | The first stored ranking per market is a rebalance. After that, a signal date is a rebalance when at least 20 completed sessions have passed since the previous rebalance signal date. Only rebalances have picks. |
| Picks | The 5 highest scores on a rebalance date, equal weight. |
| Outcome per pick | Entry at the close of the first session after the signal date; exit at the close 20 sessions after entry. Excess = pick return minus the equal-weight mean return of all stocks ranked that date over the same entry and exit. Net = excess minus the round-trip cost (IDX 0.4%, US 0.1%) for picks not held at the previous rebalance. |
| Verdict, per market | Fewer than 30 completed picks (about six rebalances): `DATA_TIDAK_CUKUP`. Otherwise `PASS` if mean net excess > 0 **and** more than 50% of picks have net excess > 0; else `FAIL`. |
| v1 | Keeps running unchanged on IDX as the comparison; its own registration above stays in force. |

Known limitations: survivorship-biased universes, a small sample (30 picks
are a minimum, not proof), picks within one rebalance move together, and
Yahoo daily data. A `PASS` means "worth trading on paper", not a proven
edge.

## v3 test plan (written 2026-11-24, before any v3 result was computed)

Diagnosis of v2 (same day): mean net excess is positive (IDX +1.72%, US
+0.80% per 20 days, all schedules pooled), but only about half the picks
beat the universe, removing each period's single best pick turns the
result negative (IDX -2.00%, US -1.61%), and drawdowns are deeper than the
universe's (IDX -33% vs -29%, US -29% vs -18%). v3 candidates target that
fragility. They are fixed here before testing:

| Id | Candidate |
|---|---|
| A | v2 as registered (top 5 by close / SMA200 - 1), the baseline |
| B | Top 10 by close / SMA200 - 1 |
| C | B, but on dates when the equal-weight universe index is below its own 200-day average, hold the universe instead (excess 0, no cost) |
| D | B, after removing the third of stocks with the highest 60-day volatility |
| E | Top 10 by (close / SMA200 - 1) divided by 60-day volatility |
| F | C and D combined |

All: rebalance every 20 sessions, hold 20, round-trip cost on changed
names (IDX 0.4%, US 0.1%), every one of the 20 schedules.

Data: the current universes (IDX 59, US 100) are the development set.
Validation uses universes never used before: about 60 further liquid IDX
stocks and about 150 US mid caps (`Evaluation/v3_research.py`), same seven
years.

Decision rule:

1. On the development set, a candidate qualifies if its mean net excess is
   positive on at least 85% of schedules in both markets (full period) and
   it improves on v2 in at least two of: excess without each period's best
   pick, share of picks beating the universe, worst drawdown.
2. On the validation universes, a qualifying candidate passes if it is
   positive on at least 85% of schedules in both markets and still
   improves on v2 in at least two of the same three measures there.
3. If several pass, the one with the higher validation "excess without
   the best pick" wins. If none passes, v2 stays and that is recorded.
   A winner is registered as v3 in a new dated section and runs alongside
   v2; it does not replace v2's registration.

### v3 test results (2026-11-24, `Evaluation/v3_research.py`)

Measures pooled over all 20 schedules: mean net excess per 20 days, share
of schedules positive, net excess without each period's best pick, share
of picks beating the universe, and the mean worst drawdown (absolute).

| Candidate | IDX dev | US dev | IDX validation (52 unseen) | US validation (146 unseen) |
|---|---|---|---|---|
| A v2 top 5 | +1.72%, 100%, -2.00%, 51%, -37% | +0.80%, 100%, -1.61%, 49%, -28% | +3.85%, 100%, -3.24%, 45%, -42% | +2.61%, 100%, -2.22%, 52%, -31% |
| B top 10 | +0.82%, 100%, -1.40%, 49%, -33% | +0.21%, 85%, -1.24%, 48%, -24% | +2.76%, 100%, -1.75%, 45%, -41% | +1.36%, 100%, -1.44%, 50%, -26% |
| C top 10 + regime | +0.59%, 95%, -1.02%, 49%, -36% | +0.30%, 95%, -1.03%, 48%, -24% | +2.60%, 100%, -1.55%, 45%, -46% | +1.53%, 100%, -1.05%, 51%, -26% |
| D top 10 low vol | +0.36%, 95% | -0.67%, 0% | (not qualified) | |
| E trend / vol | +0.84%, 100% | -0.04%, 50% | (not qualified) | |
| F C + D | +0.21%, 80% | -0.51%, 0% | (not qualified) | |

Stage 1 qualified B and C. Stage 2: B passed (positive on every schedule,
better on two of three measures in both validation markets); C missed on
IDX (only one of three: deeper drawdown). Decision under the rule: **B**.

Reading:

* The v2 trend rule generalises: on 198 stocks never used before it was
  positive on all 20 schedules in both markets. This is the strongest
  evidence so far that v2 is not a lucky fit.
* No candidate raised the share of picks that beat the universe (45-52%
  everywhere). Trend following earns from a few large winners; that is the
  nature of the signal, not a bug.
* B trades return for robustness: about half v2's mean excess, less
  dependence on the single best pick, and a shallower drawdown.

## v3 registration (2026-11-24)

v3 = the v2 ranking with the **top 10** picks instead of 5. Everything
else is the v2 registration: model, universes, signal dates, rebalance
dates, entry, exit, costs and the verdict rule (30 completed picks per
market, mean net excess > 0 and more than 50% of picks with positive net
excess). v3 picks are the rows ranked 1-10 on v2 rebalance dates in
`v2_rankings`, so both versions come from the same stored rankings. v2
keeps its own registration and verdict; v3 runs alongside it.

## 2026-12-22 addendum: frozen final verdict for v2 and v3

The v2 and v3 rules above are unchanged except for one clarification of
when the verdict is judged. Until now the verdict was recomputed every day
from all completed picks, so a `PASS` could turn into a `FAIL` and back as
new picks completed. From this section on, per market and per version:

- The **final verdict** is judged once, on the completed picks of every
  rebalance up to and including the earliest rebalance at which the
  cumulative number of completed picks reaches 30. The whole rebalance that
  crosses 30 is included, because its picks move together. The verdict rule
  itself is the registered one (mean net excess > 0 and more than 50% of
  picks with net excess > 0).
- Picks from later rebalances stay in the running numbers (`completed`,
  `mean_net`, `hit_rate`) as information only. They cannot change the final
  verdict.
- Until 30 picks have completed the verdict stays `DATA_TIDAK_CUKUP`.
- Nothing is stored: `Evaluation/v2_evaluation.py` derives the cohort and
  the verdict from `v2_rankings` and prices on every run, and reports the
  cohort as `final` (`signal_date`, `completed`, `mean_net`, `hit_rate`).
  `Tests/test_v2_evaluation.py` checks that later picks do not move it.
- v1 is not affected and this rule is not applied to it retroactively.

Honest status when this was written: the latest published dashboard
snapshot showed 0 completed v2 and 0 completed v3 picks in both markets, so
the rule was fixed before any v2 or v3 outcome existed in that snapshot. The
data behind the live database was not inspected for this change.

## 2026-12-25 addendum: the v1 test is finished, verdict FAIL

Numbers from the public dashboard snapshot of 2026-12-23 (official sample,
signals from 2026-11-24 on), under the unchanged v1 rules:

| Measure | Value | Needed for PASS |
|---|---|---|
| Completed BUY signals | 71 (30 more pending) | at least 30 |
| Hit rate (excess > 0) | 47.9% | more than 50% |
| Mean excess return | +0.14% | more than 0 |
| Mean forward return | -1.41% | not part of the rule |

The verdict is **FAIL**: a v1 `BUY` beat the watchlist slightly less often
than a coin flip. v1 is not tuned or restarted. It keeps running unchanged
as the comparison the v2 registration asks for, and its labels must not be
read as advice.

Two facts about the sample, for anyone who reuses it:

- 21 of the 101 official `BUY` signals come from a scan before 09:15 WIB. At
  that time the newest daily bar can still be the previous session's.
- `fundamental` was `undervalued` in all 1,595 successful official scans, so
  valuation never separated one stock from another and `BUY` depended on the
  price trend (and, rarely, news) alone.

## 2026-12-25 addendum: data checks before a v2/v3 ranking is stored

The v2 and v3 rules (score, universes, picks, rebalance rule, outcome, costs,
verdict) are unchanged. What changed is when `v2 rank` accepts its input:

- A ranking is refused when it covers fewer than 95% of the stocks in the
  previous stored ranking of that market. Yahoo sometimes serves a last
  session that is only partly filled; until now 20 stocks were enough, and the
  picks could come from a fraction of the universe. A refused run is tried
  again every hour while the scheduler runs.
- A signal date older than the newest stored one is refused. `--as-of` with a
  past date used to add a rebalance whose outcome was already known.
- Bars dated today in the market's time zone are ignored even when `--as-of`
  lies in the future.

Effect on the running test: no stored ranking had fewer than 59 (IDX) or 99
(US) stocks, and none was back-dated, so nothing recorded so far changes. One
deviation is recorded here: on 2026-12-23 the US run found an empty last
session and stored nothing, so the second US rebalance has signal date
2026-12-23 instead of 2026-12-22.

## 2026-12-25 addendum: outcomes are stored, prices no longer change them

The v2/v3 rules are unchanged. Until now every evaluation asked Yahoo for the
entry and exit prices again. When Yahoo later dropped a stock (a delisting, a
new ticker), its finished picks went back to "pending", another rebalance
moved into the frozen group and the "final" verdict could change: in a
synthetic test one delisting flipped 4 of 60 verdicts.

From this section on, `python main.py v2 rank` writes the entry close, the
exit close and the last known close of every ranked stock to `v2_outcomes`
once the holding period of a rebalance has ended and at least 95% of the
stocks have both prices. A stored outcome is never replaced. Rebalances that
are not stored yet are still evaluated from Yahoo.

## Second test: strength (registered 2026-12-25)

**The verdicts above stay as registered and keep being reported.** This is an
extra test, because the registered one separates skill from luck poorly.
Measured on seven years of prices (2019-12 to 2026-12, the registered
universes, all 20 rebalance schedules, every possible window):

| Rule | Real v2 ranking passes | Five random stocks pass |
|---|---|---|
| Registered verdict, IDX | 37% | 17% |
| Registered verdict, US | 38% | 27% |
| **Strength test, v2, both markets** | **40%** | **8%** |
| Registered verdict v3, IDX / US | 33% / 33% | 17% / 26% |
| Strength test, v3, both markets | 21% | 8% |

| Item | Rule |
|---|---|
| Sample | Rebalances with a signal date from **2026-12-23** on. Their outcomes were unknown when this was written. The first rebalances (IDX 2026-11-25, US 2026-11-23) do not count; the US one had already ended, its result was not looked at. |
| Stocks | The stored ranking without stocks that did not trade at all in the 20 sessions up to the signal date. They cannot be bought, but their frozen price climbs the ranking when the market falls (WIKA, suspended since February 2025, was in the IDX top 10 on 42 days up to November 2026). |
| Picks | The 5 (v2) and 10 (v3) best remaining stocks, equal weight. |
| Value per rebalance | Mean return of the picks minus the mean return of all remaining stocks, minus the round-trip cost for the share of picks that is new. Same entry and exit as v2. **One number per rebalance**, because picks of one date move together and are not separate evidence. |
| Stock halted during the hold | Counts with its last close instead of dropping out. |
| Decision | Once both markets have **12** finished rebalances: t = mean / (standard deviation / sqrt(24)) over the first 12 of each market. **PASS** if t is at least **1.0**, else **FAIL**. Before that `DATA_TIDAK_CUKUP`. Later rebalances change nothing. |
| Main result | v2. The v3 result is reported next to it, but was expected to be weak from the start. |

How to read it:

- The decision comes after about a year (December 2027 if no run is missed).
  There is no honest shortcut: with fewer rebalances the test cannot
  tell the two columns above apart.
- `PASS` is five times likelier for the ranking as it behaved in the past than
  for random picks. It is evidence, not proof, and the 40% is optimistic:
  the rule was developed on the same prices.
- `FAIL` does not show that v2 is useless. Even the real ranking fails 60% of
  the time. It means that the evidence is too weak to act on.

Implementation: the `strength` block of `Evaluation/v2_evaluation.py`.

## 2026-12-25 addendum: v1 is retired

The scheduled v1 scans, their Telegram messages and the closing recap stop
with the version that contains this section. The last scan day is the newest
`scan_time` in `ranking_snapshots`.

- **Why now:** the v1 test has its verdict (FAIL, above), and nothing waits
  for more v1 signals.
- **Deviation from the v2 registration:** it says that v1 "keeps running
  unchanged on IDX as the comparison". That comparison ends here. No v2 or v3
  number uses v1: their benchmark is the equal-weight mean of the ranked
  stocks. Their rules, picks, dates and verdicts are unchanged.
- **What stays:** all stored scans, `Evaluation/signal_evaluation.py` and the
  dashboard's v1 pages. Signals whose five days have not ended yet still
  complete there. They change the running numbers, not the recorded verdict.
- `python main.py scan` still runs a v1 scan by hand. Such a scan is not part
  of the test.
