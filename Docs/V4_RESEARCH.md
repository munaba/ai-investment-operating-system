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
the baseline itself is also tested honestly here for the first time. (Added later: the
source lacks about a dozen stocks that left the exchange before 2021.)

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
that one), and so is a false session on Saturday 2021-05-22. The results of the shortened run had been seen by then: no candidate
passed. The plan is unchanged.

## Results (2026-12-25)

**No candidate passes. There is no v4, and v2 and v3 stay as they are.**

Per 20 sessions, after costs, compared with the equal-weight group. "Gain" is
the difference from Base on the same days.

| | Net | Gain | t of gain | Gain, 1st / 2nd half | Start days better | Placebos beaten |
|---|---|---|---|---|---|---|
| **IDX, daily top 100, 2020-07 to 2025-01** | | | | | | |
| Base | +2.56% | | | | | |
| I1 foreign flow | +0.87% | -1.68% | -2.17 | -2.07% / -1.29% | 0% | 42% |
| I2 buffer | +2.32% | -0.23% | -0.91 | -0.54% / +0.07% | 25% | |
| I3 both | +1.45% | -1.11% | -1.47 | -1.21% / -1.00% | 0% | 77% |
| **US, v2 list, 2020-12 to 2026-11** | | | | | | |
| Base | +0.16% | | | | | |
| U1 return on assets | +0.34% | +0.17% | 0.84 | -0.07% / +0.42% | 65% | 93% |
| U2 earnings surprise | +0.26% | +0.10% | 0.36 | -0.18% / +0.37% | 65% | 93% |
| U3 both | +0.19% | +0.02% | 0.09 | -0.36% / +0.41% | 60% | 85% |
| U4 buffer | +0.27% | +0.11% | 1.05 | +0.16% / +0.05% | 80% | |
| **US, v3 validation list** | | | | | | |
| Base | +1.15% | | | | | |
| U1 return on assets | -0.68% | -1.83% | -2.53 | -3.12% / -0.55% | 0% | 2% |
| U2 earnings surprise | -0.11% | -1.26% | -1.79 | -2.55% / +0.03% | 0% | 30% |
| U3 both | +0.01% | -1.14% | -1.53 | -2.47% / +0.18% | 0% | 51% |
| U4 buffer | +1.22% | +0.07% | 0.53 | +0.31% / -0.17% | 65% | |

What this says:

- **Foreign flow adds nothing on IDX.** Its daily rank correlation with the next
  20 sessions is -0.001 (t -0.05). Mixing it in costs as much as mixing in noise.
  So the loss of I1 is no evidence against foreign flow: any second score with
  half the weight dilutes the trend. Other ways to use it were not tried.
- **Profits do not help the trend rule in the US.** The small gain on the large
  caps is within luck, and on the mid caps it costs more than 1% per period,
  mostly in the first half.
- **The buffer cuts trading** (new names per rebalance from about 40% to 25%)
  but does not raise the result after costs.

### The trend rule itself, without survivorship bias

Exploratory, not a registered test. Until now v2 had only been tested on lists
of stocks that are liquid today. On the daily top-100 group it still works:

| IDX, 2020-07 to 2025-01 | Net per 20 sessions | t | Start days positive | Worst drawdown |
|---|---|---|---|---|
| Top 10 (v3 rule) | +2.56% | 2.88 | 100% | -38% |
| Top 5 (v2 rule) | +3.89% | 2.81 | 100% | -53% |
| Top 10 with 1% costs | +2.31% | 2.60 | 100% | -38% |
| Top 10 of the fixed v2 list | +1.45% | 2.10 | 100% | -20% |

It beats all 300 random rankings on IDX and on the US mid caps, but only 78% of
them on the US large caps, the list that runs live.

A second, independent implementation from the raw files gave the same numbers
and no look-ahead that matters. It also found how fragile the IDX result is:

- **Few winners carry it.** Five of 183 picked stocks bring 62% of the gain.
  Without them (WIFI, DMMX, RAJA, BBHI, BRIS) the top 10 earns +1.0% per period
  and t is about 1.5. Only 47% of the picks beat the group.
- **Most of it is old.** By year of the signal: 2020 +7.1%, 2021 +4.4%, 2022
  +1.6%, 2023 -0.9%, 2024 +2.5%. The second half alone is not significant (t 0.8).
- **The t values are generous.** With equal weights for the 19 overlapping lags,
  2.88 becomes about 2.5. The 20 start days share the same months, so "100%"
  is weaker evidence than it looks.
- Trading limits do not break it: +2.3% when picks that rise 9.5% or more on the
  entry day are skipped, +2.5% with entry a day later.

Choosing the group anew every day is not clearly better than the fixed
list (top 10: +0.71% per period in absolute return, t 0.64) and falls deeper.

## Can the data be had?

| Data | History | Live use |
|---|---|---|
| IDX foreign flow | Free copies of the official file, 2019 to 2026 | No clean automatic source: the terms of idx.co.id forbid scraping. By hand, or paid from about Rp140,000 a month |
| US filings | Free from the SEC with filing dates, since 2009 | Same source |
| IDX fundamentals | **No free source with publication dates.** Yahoo has five quarters and no dates. Two vendors claim both (FinancialFilings: 500 free credits a month; EODHD) | Unverified |

## What published studies say

From a literature search. The effects are from other periods and mostly from
long-short portfolios.

- Trend plus profitability beat momentum alone after costs in US data
  ([Novy-Marx and Velikov](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf)).
  The test above did not find that in 2020 to 2026.
- On IDX, value and quality are supported better than momentum
  ([Li, Wei and Zhang](https://ira.lib.polyu.edu.hk/bitstream/10397/107868/1/Li_Risk_Factors_Indonesian.pdf)).
  AIOS cannot test this without the missing data.
- Seven years hold about 87 separate 20-session periods. With ten candidates the
  best one looks good by luck alone
  ([Bailey and Lopez de Prado](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf)).

## Next

1. v2 and v3 keep running towards their registered verdicts.
2. The only idea left with support is value and quality for IDX. It needs a
   vendor whose publication dates are checked first.
3. Any new candidate gets its own dated plan before its first result. The seven
   tries above count against it.
