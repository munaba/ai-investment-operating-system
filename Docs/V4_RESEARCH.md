# v4 research

Exploratory. Nothing here changes a live signal, and the registered v2 and v3
tests in [SIGNAL_EVALUATION.md](SIGNAL_EVALUATION.md) keep their rules.

## Test plan (written 2026-12-25, before any v4 result was computed)

**Question.** v2 and v3 use prices only. Does one new kind of information make
the ranking better after costs?

**What had been looked at before this was written:** coverage, publication lags
and data errors of the files below. No return of any v4 candidate.

### Data

| | IDX | US |
|---|---|---|
| Prices | Official daily data of all 958 listed stocks, 2019-07-29 to 2025-02-21 ([Dataset-Saham-IDX](https://github.com/wildangunawan/Dataset-Saham-IDX), commit `bc0ac77`, CC BY-NC 4.0, data owned by BEI). Adjusted for splits and rights, not for dividends. | Yahoo daily closes, seven years, dividends included |
| New information | Shares bought and sold by foreign investors, per stock and day | Net income and assets with the date of the filing (SEC, `data.sec.gov`) |
| Stocks | **Chosen anew every day:** the 100 stocks with the highest median traded value over 60 days, traded on at least 55 of them, listed for 252 sessions. 273 stocks were in this group at some time. | The fixed v2 list (99) and the v3 validation list (146) |

The daily IDX group removes most of the survivorship bias of the v2 list, so
the baseline itself is also tested honestly here for the first time.

### Candidates

All: long only, top 10, entry at the next close, held for 20 sessions, all 20
start days, the costs of v2 (IDX 0.4%, US 0.1%). Combined scores are the plain
mean of percentile ranks. No weight is fitted.

| Id | Market | Score |
|---|---|---|
| Base | both | close / 200-day average - 1 (the v3 rule) |
| I1 | IDX | Base + net foreign buying over 20 sessions / volume |
| I2 | IDX | Base with a rank buffer: a held stock stays while it ranks in the top 20 |
| I3 | IDX | I1 with the buffer of I2 |
| U1 | US | Base + return on assets, last four quarters |
| U2 | US | Base + earnings surprise: change of quarterly net income against a year earlier / standard deviation of the previous changes |
| U3 | US | Base + both |
| U4 | US | Base with the buffer of I2 |

Filed numbers count from the close of the session after the filing date. A
stock without the new number gets the middle rank for it.

### Measure and decision

The measure is the mean net return over the equal-weight group per 20 sessions.
Every candidate is compared with Base on the same days. A candidate **passes**
only if all four hold (US: in both stock lists):

1. The mean gain over Base is positive in both halves of the period.
2. It beats Base on at least 85% of the 20 start days.
3. The gain has a Newey-West t (lag 20) of at least 2.0.
4. For new information (I1, I3, U1, U2, U3): the gain is larger than that of at
   least 95% of 400 placebos, in which every stock gets the numbers of another
   random stock of the group.

Seven candidates are tried, so one lucky pass is quite possible even with these
rules. A pass therefore means "register it and run it next to v2", never
"replace v2". If nothing passes, v2 and v3 stay as they are.

Reported for every candidate but not part of the decision: share of picks above
the group, result without the best pick, turnover and worst drawdown.

### Correction of the data, 2026-12-25

The first IDX run ended in January 2024. The source has one row dated Sunday
2024-01-07; it made every stock look unlisted for the next 252 sessions. Days
on which fewer than half of the usual stocks have a row are now dropped (only
that one). The results of the shortened run had been seen by then: no candidate
passed. The plan is unchanged.
