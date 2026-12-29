# Changelog

## Unreleased

- **Informational fragility notes (#98, D31).** A new report section shows how far the
  numbers behind each PASS and WATCHLIST name can move: the PEG cushion (how much the
  average FY1 EPS can fall before PEG exceeds 2), PEG at the lowest and highest estimate,
  the tax rate, last-quarter SBC beside TTM, and receivables against revenue on the year.
  A tax rate below 5%, SBC up by 1 point or receivables up by 10 points is marked `check`.
  The export gains 11 columns, including the 30- and 90-day change in the FY1 estimate, and
  the raw snapshot now stores Yahoo's `eps_trend` table. No verdict, track or rank changes.
  Cache schema `v15`.

- **Informational CYCLICAL flag and concentration line (#15, D3).** A name whose gross
  margin swung by 5 points or more (stddev over the newest 3 fiscal years) is tagged
  `CYCLICAL`. Flagged PASS, WATCHLIST and NEEDS_DATA names get a report section that says
  whether the margin is at its high or already below it. A second line shows how many PASS
  names share a sector or industry. Both are in the export header, and the export gains
  `cyclical` and `gm_stddev_3y`. On the December snapshot SNDK, NEM and STX are flagged.
  No verdict, track or rank changes.

- **Delisted stocks are no longer screened (#91, D30).** Yahoo keeps serving a delisted
  company's statements and last quote, with a false listing date, so AES and TECH showed up
  as recent IPOs in the December snapshot. A name with no quote or price bar in the 10 days
  before the run is now "could not source" (`may be delisted`). A listing date more than 10
  days away from the first price bar is treated as unknown and flagged, so a wrong date
  can't set aside a company that still trades. The 12-month seasoning rule is unchanged.
  Cache schema `v14`.

- **Annual figures all come from the same fiscal year (#90, D29).** A line missing in the
  latest year was silently read from an older one: ABNB used FY2022 capex with FY2025
  revenue. Capex, net income or diluted shares missing for that year is now "could not
  source", with the date. Missing SBC is assumed zero only for a company that doesn't
  report it; if it reported SBC in the last two fiscal years or in any quarter Yahoo
  shows, the name is "could not source" too. Data health lists those names and warns from
  5. ABNB, COIN, FTV, LNT, FANG, RSG and MELI (and FFIV in December) are no longer
  screened on mixed years; no PASS or WATCHLIST name changes. Cache schema `v13`.

- **`--universe qqq` refreshes again (#89, D28).** Nasdaq's API stopped answering scripts,
  so the QQQ list now comes from Invesco's own holdings API, dated by the file. The Nasdaq
  index list is the second source. If both fail, the error explains each one, and either
  source's page saved from a browser as `holdings/qqq-holdings.csv` is accepted as it is.

- **Works with Yahoo's December 2026 statement change (#84, D27).** Requires
  `yfinance>=1.9.0`: older versions skip nearly every name with "no diluted share
  history". The new revenue codes are wrong or defined differently for some names (HON,
  MO), so Total Revenue is checked against Cost Of Revenue + Gross Profit, and a name
  that disagrees uses the sum everywhere. The annual basis uses only fiscal years with
  both revenue and operating cash flow, and an absent Operating Cash Flow row is derived
  from Free Cash Flow and capex (ASML). Every repair is flagged. Data health counts
  corrected and unchecked revenue, and warns "the data source probably changed" when
  most names skip for one cause. `Financial Conglomerates` (VOYA) is now
  `NOT_APPLICABLE`. Cache schema `v12`.

- **`NOT_APPLICABLE` for balance-sheet financials (#9, D2).** Banks, insurers, securities
  brokers, asset managers and lenders are set aside before any metric math, in their own
  report section and with the reason in the export, instead of passing or failing on
  cash-flow metrics that mean nothing for them. The rule is a Yahoo industry list, plus
  total assets / revenue ≥ 3.0 inside Credit Services (COF, SYF, AXP out; V, MA, PYPL
  in). Exchanges, data firms and insurance brokers are still screened, with a reworded
  `financial_sector_note`. A name whose label or ratio is missing is screened and marked
  `applicability not checked: <cause>`, with a data-health warning when it is PASS or
  WATCHLIST. Covered names without a capex line (JPM, BAC, AIG, …) are no longer "could
  not source"; the capex-gap warning threshold drops from 10% to 4%. On the 2026-11-23
  QQQ + SPY snapshot 52 names change status, including AMP and COF (were PASS) and BX
  and IBKR (were WATCHLIST).

- **Data-health block on every run (#13).** Printed under the header and written to
  the export header; informational only, no verdict, track or rank changes. Facts:
  constituent source and age, skips grouped by cause, assumed-zero counts with the
  PASS / WATCHLIST names that rely on them, basis mix with the causes of the annual
  basis, growth basis (D22), SEC fill outcomes (D25), PEG distribution and
  FX-converted consensus. Warnings cover timeouts, two or more names skipped for one
  cause, a capex gap wider than the usual bank / insurer / REIT one, a failed or
  switched-off SEC fill, one sector holding at least 70% of the INSUFFICIENT_HISTORY
  names, and unusual assumed-zero, basis or PEG patterns. New module
  `etf_screen/health.py`.

- **Missing quarters filled from SEC filings (#74, D25).** When Yahoo's TTM window
  has a hole (D23), the quarter's filed 10-Q / 10-K value from SEC companyfacts fills
  it, instead of a fallback to an annual figure up to 9 months stale. Only filed values
  are used: a direct 3-month fact, or two year-to-date facts subtracted (FY − 9M for a
  fiscal Q4); diluted shares only from a direct fact. Each line must match Yahoo within
  1% on the quarters Yahoo reports. Every filled cell is flagged. US filers only. The
  fill needs `SEC_USER_AGENT`, read from the project `.env` by the CLI (new minimal
  loader). Without it, or on any SEC failure, the annual fallback stands with a note.
  On the 2026-11-23 QQQ + SPY snapshot, 25 of 63 annual-fallback names return to TTM.
  APH flips REJECTED → PASS (net debt / FCF 3.13 → 2.67). New module
  `etf_screen/sec.py`; cache schema `v11`.

- **PEG on one basis (#6, D1).** Growth no longer divides an analyst forward
  EPS by GAAP trailing EPS. Both providers now use the consensus EPS for the
  current and next fiscal year:
  `PEG = (price / EPS_FY1) / (100 × (EPS_FY1 / EPS_FY0 − 1))`. Missing,
  non-positive or other-currency estimates make PEG untestable (`NEEDS_DATA`
  path); consensus growth ≤ 0 is now a failed PEG (`REJECTED`, never
  `NEEDS_DATA` or `WATCHLIST`). `PEG_MAX` stays 2.
- New informational fields `eps_fy0`, `eps_fy1`, `estimate_currency`,
  `fy1_analysts` (cached, overridable, exported). The `NEEDS_DATA` hint names
  the cause and the basis for override values.
- `forward_eps_growth` is `None` when unknown (was a `0.0` sentinel); the cache
  key is versioned so same-day entries from older code are refetched.

- **Foreign filers screen on an honest basis (#58, D18).** PDD, BABA, JD, BIDU
  (and ABNB, APP) were skipped as "operating cash flow / capex missing": Yahoo has
  no quarterly capex for them, but complete annual statements. A quarterly capex
  gap, or a quarterly SBC gap with SBC on the annual statement, now moves the whole
  company to the annual basis. Market cap is converted to the statement currency
  before P/S (CNY, EUR reporters); no FX rate means a skip. Converted names show no
  unlock price until #62. Cache schema is `v5`.

- **One-off items in consensus FY0 (#61, D19).** For companies whose street EPS
  is GAAP EPS (checked per quarter against the statement), street actual minus
  normalized EPS over the reported FY0 quarters is the one-off amount inside
  consensus FY0. At 10% of FY0 or more (either sign) PEG is untestable instead of
  failed or passed. Adjusted-EPS reporters are left alone (their consensus already
  excludes one-offs). New informational `street_basis` field; `NEEDS_DATA` entries
  carry a verification task (console and export columns `one_off_*`). US issuers
  with one currency only. A data problem is noted per name ("one-off check
  unavailable"); structural causes (mixed basis, non-US, FMP) get one console line
  and the `one_off_unavailable_cause` export column.
  Cache schema is `v7`.

## v0.2.1 — 2026-07-10

Live-fire fixes from the first real v0.2 runs (QQQ / Israel-tech /
Japan-automation, 2026-07-09).

- **TTM basis triggers again.** Yahoo now publishes only ~5 quarterly statement
  columns, so the v0.2 TTM condition (8 revenue quarters for a summable
  prior-year TTM) never held and every live name fell to ANNUAL basis. Level
  metrics still sum the newest 4 quarters (true TTM); growth now derives from
  the newest quarter vs its date-aligned year-ago counterpart — both raw
  sourced lines, flagged, never estimated — with the 8-quarter true-prior-TTM
  path kept for when it exists and the honest annual fallback unchanged.
- **IPO dates source again.** yfinance renamed Yahoo's first-trade field to
  `firstTradeDateMilliseconds` (epoch ms); the extractor now honors both names,
  each per its documented unit. RECENT_IPO works in live runs (SPCX verified);
  the never-guess rule and `ipo_date_unknown` flag are unchanged.
- **`NEEDS_DATA` classification.** "PEG untestable" is no longer conflated with
  "PEG failed": a profitable name whose only blocker is an uncomputable PEG
  (no forward estimates — unsponsored ADRs like Keyence) while every testable
  gate passes gets its own section/export status with an overrides.json hint.
  A computable failed PEG keeps its v0.2 fate; Track B stays barred.
- **Capex-intensity annotation on earnings-quality failures.** The EQ ratio
  can't tell accrual rot from reinvestment (NVDA 0.76, TSM 0.58); when capex
  exceeds 15% of revenue over the same window, the rejection carries "EQ
  shortfall may reflect capex intensity, not accruals" and the figure is
  exported. The threshold itself is unchanged.
- **One `_run_quality_gates` source.** The duplicated qualifier gate block
  (real track vs WATCHLIST/NEEDS_DATA candidacy) is now a single closure, so a
  future gate can't be added to one path and forgotten in the other.
- **Universe hygiene.** CYBR removed (acquired by Palo Alto Networks,
  delisted); DAIUF→DFKCY (prefer the sponsored ADR); dead HRLBF→HSYDF; TSEM
  kept (its 07-09 failure was a transient Yahoo miss). README notes that ROIC
  on negative-equity names (BKNG) renders N/A/unstable by construction.
- **Exports default to `results/`.** Runs now write to the git-ignored
  `results/` directory instead of the repo root (`--out` still overrides);
  committed curated snapshots live only in `examples/`.
- **QQQ static fallback → 2026-07-09.** Bundled Nasdaq-100 list refreshed from
  the live Wikipedia fetch that day (103 tickers, including SPCX added
  2026-07-07). Preferred refresh path: drop the official Invesco QQQ holdings
  CSV at `holdings/qqq-holdings.csv` and regenerate via `--holdings`.
- **`NEEDS_DATA` hint mentions `market_cap`.** Completing PEG against a fictional
  Yahoo OTC/ADR cap (Keyence/KYCCF P/S 0.1) would finish the screen against a
  fictional valuation — overrides may need a verified `market_cap`, not just
  forward estimates.
- **`otc_adr_data_suspect` flag (informational).** 5-letter OTC ADR convention
  (ends in Y or F); Yahoo caps/statements for these lines are routinely broken.
  Never a gate.
- **Financial Services asterisk (informational).** Results in sector
  `Financial Services` carry *"balance-sheet business — leverage/FCF/GM metrics
  unreliable; analyze via sector-appropriate measures"* in console + export.
  Never changes a verdict.
- Live-network acceptance tests under `RUN_LIVE_TESTS=1`.

## v0.2 — 2026-07-08

- **README "Reading a result" walkthrough.** One full mock run exercising
  every terminal state (PASS with all annotations, WATCHLIST with unlock
  prices, RECENT_IPO, every gate rejection, INSUFFICIENT_HISTORY), walked
  through gate by gate.

- **ROIC history (advisory).** Snapshot ROIC (unchanged as a gate) is now
  joined by a multi-year median over up to 10 annual periods, plus the year
  count used. A `roic_durable` annotation is added when the median is ≥ 15%
  over ≥ 5 usable years — evidence of a moat wide enough to survive one bad
  year. Purely informational; never affects `passed`/`track`/ranking.
- **Earnings-quality gate.** New rejecting gate in the balance-sheet-gate
  family: cumulative 3-year adjusted FCF ÷ cumulative 3-year net income must be
  ≥ 0.8 for names with cumulative net income > 0. Catches profits that never
  become cash (aggressive revenue recognition, ballooning receivables). N/A,
  never a fail, when cumulative net income isn't positive.
- **Gross-margin level & stability (advisory).** Latest gross margin + stddev
  over up to 10 annual years; GM ≥ 40% with stddev < 5pp over ≥ 5 years earns a
  `pricing_power` tag. Names without a cost-of-revenue line (banks, insurers)
  are `gm_not_applicable`. Informational columns only — never a gate.
- **Curated ticker-list files (`--tickers-file`).** Plain-text thesis-driven
  universes (one ticker per line, `#` comments); two starter lists committed
  under `universes/` (US-listed Israeli tech; Japanese automation ADRs, with
  the OTC data-quality caveat documented in-file). Duplicates dropped with a
  note; empty files and junk lines are loud errors.
- **Watchlist mode.** Names passing every quality gate but failing only the
  valuation filters are classified `WATCHLIST` (own section + export rows)
  with pre-computed **unlock prices** — the price at which P/S = 0.5 × growth%
  and/or PEG = 2.0. Quality-and-valuation failers stay plain rejected;
  profitable PEG-N/A names stay barred; zero/negative growth → unlock N/A.
- **Entry-timing annotations (informational).** `ATH%` (distance from the
  all-time high) and `3M%` (trailing 3-month return) from split/dividend-
  adjusted closes; `HOT` tag when the 3-month return exceeds +50% within 20%
  of the ATH — a patience case for the anti-FOMO entry rule, never a
  rejection. Never affects pass/fail, tracks, or ranking.
- **`RECENT_IPO` classification.** Names listed within the last 12 months
  (`--ipo-seasoning-months`, `0` disables) are set aside in their own section,
  never in the shortlist — unseasoned listings break the history-based inputs
  and carry hostile base rates. Unknown first-trading date → screened normally
  and flagged `ipo_date_unknown`, never guessed.
