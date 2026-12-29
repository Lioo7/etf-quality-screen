# etf-quality-screen

A small, well-tested CLI that screens the current Invesco QQQ (Nasdaq-100)
constituents — or any ETF/ticker list — through a four-filter, two-track
quality-growth methodology — with balance-sheet and multi-year durability gates
layered on top — pulling live fundamentals from a **pluggable** data provider.

> ⚠️ **Disclaimer — not investment advice.** This tool is for **educational and
> screening purposes only**. It is not investment advice or a recommendation to
> buy or sell any security. Data is pulled from free/third-party sources and may
> be **inaccurate, incomplete, or stale** (see the confidence flags). Always
> verify figures independently and consult a qualified professional before making
> any financial decision.

Screening logic and data sourcing are kept strictly separate:

| Module | Responsibility | Network? |
| --- | --- | --- |
| `etf_screen/screen.py` | `Company`, `evaluate()` (filters, tracks, gates), ranking | No |
| `etf_screen/providers.py` | `DataProvider` ABC + yfinance / FMP / Mock | Yes |
| `etf_screen/constituents.py` | resolve ETF holdings → tickers (Wikipedia, static, or issuer CSV) | Yes |
| `etf_screen/cache.py` | per-day disk cache | No |
| `etf_screen/cli.py` | argparse entrypoint + reporting | — |

## Methodology

![Quality-growth stock screen poster: four first checks (Rule of 40, price to
sales, PEG, stock pay), quality checks (net debt, goodwill, earnings quality), a
3-year check, the three results (PASS, WATCHLIST, REJECTED), and warnings that
never change a result.](docs/architecture.png)

The poster leaves out the separate route for loss-making companies.

All metrics are computed from **raw statement lines** — never pre-packaged
ratios.

- **Revenue growth** = TTM revenue vs. prior TTM, %.
- **FCF** = operating cash flow − capex. **Adjusted FCF** = FCF − stock-based
  comp (SBC is treated as a real economic cost). Margins use adjusted FCF.
- **P/S** = market cap / TTM revenue. **SBC %** = SBC / revenue.
- **Net dilution** = YoY change in diluted shares, %.
- **PEG** = forward P/E ÷ forward EPS growth %, both on one basis: analyst
  consensus EPS for the current (FY0) and next (FY1) fiscal year, so
  `PEG = (price / EPS_FY1) / (100 × (EPS_FY1 / EPS_FY0 − 1))`
  ([D1](docs/decisions.md)). PEG is **untestable** (never coerced to a number)
  when either estimate is missing or ≤ 0, the estimates are in another currency
  than the price, or there is no price. Consensus growth ≤ 0 is a **failed** PEG,
  not missing data. Fewer than 3 FY1 analysts adds a `low-confidence` note.

**Four filters:** ① Rule of 40 (`growth% + adj FCF margin% ≥ 40`) · ② PEG ≤ 2.0
(Track A only) · ③ P/S guardrail (`P/S ≤ 0.5 × growth%`) · ④ SBC ≤ 15% of revenue.

**Two tracks** (a name passes if it clears *either*):

- **Track A — profitable compounders:** must pass all four filters, including PEG.
- **Track B — hyper-growth, PEG-exempt:** Rule of 40 + P/S guardrail + SBC,
  **plus** a quality gate (`adjusted FCF > 0` AND `net dilution < revenue growth`).
  Reachable **only** when PEG is genuinely N/A.

> ⚠️ **Critical rule:** Track B is for names where PEG is genuinely N/A
> (GAAP-unprofitable). A *profitable* name that fails PEG is **rejected** — it must
> not slip into Track B. The `PriceyButProfitable` acceptance test enforces this.

**Pre-revenue firewall.** Before any of the above runs, a name with no trailing
revenue (`revenue_ttm ≤ 0`) is short-circuited to `PRE_REVENUE` — no growth, no
margin, no divide-by-zero. (A name with revenue now but a zero *prior* year is a
separate "not evaluable" case.)

**Balance-sheet financials.** Banks, insurers, securities brokers, asset managers and
consumer lenders are set aside as `NOT_APPLICABLE` before any metric math, in their own
report section. It is not a rejection: loan, deposit, float and client flows run through
their operating cash flow, so FCF margin and the Rule of 40 mean nothing (in Nov 2026
Capital One "passed" with a 40.7% adjusted FCF margin). The status wins over every other
one except `PRE_REVENUE`, and is never ranked. The rule
([D2](docs/decisions.md)) reads Yahoo's sector and industry:

| Yahoo industry (`Financial Services`) | Treatment | Examples |
| --- | --- | --- |
| Banks, Capital Markets, Asset Management, Insurance (all but brokers), Mortgage Finance, Financial Conglomerates | `NOT_APPLICABLE` | JPM, GS, AMP, PGR, VOYA |
| Credit Services, total assets ≥ 3.0× revenue | `NOT_APPLICABLE` | COF, SYF, AXP |
| Credit Services, total assets < 3.0× revenue | screened | V, MA, PYPL |
| Financial Data & Stock Exchanges, Insurance Brokers, Shell Companies | screened | CME, SPGI, AON |

Many banks publish no capex line. For a covered name capex is then *unknown* (never 0,
and never read) instead of a "could not source" skip. When the sector, the industry or
the Credit Services ratio is missing, or the industry is in neither list, the name is
screened normally and marked `applicability not checked: <cause>`; the data-health block
warns if such a name is on the shortlist or the watchlist. A separate bank methodology is
not planned.

**Balance-sheet gates (current snapshot).** A name that clears the snapshot is
then checked against its latest balance sheet — these can only *reject*, never
rescue:

- **Leverage** — net debt ÷ FCF ≤ 3 (net-cash names pass automatically; net debt
  with non-positive FCF fails).
- **Goodwill** — goodwill ≤ 40% of total assets (catches goodwill-heavy serial
  acquirers).
- **ROIC** — pre-tax operating income ÷ invested capital ≥ 10%. Applied **only to
  a Track-A name under `strict` consistency mode**; advisory (never a failure)
  when it can't be computed.
- **Earnings quality** — cumulative 3-year adjusted FCF ÷ cumulative 3-year net
  income ≥ 0.8, for names with cumulative net income > 0 (either track).
  Profits that never become cash are the classic accounting red flag —
  aggressive revenue recognition, ballooning receivables, capitalized costs.
  A single year is noisy from working-capital swings, so this cumulates over 3
  years (fewer if that's all the history has, and the shorter basis is
  reported); **N/A, never a fail**, when cumulative net income isn't positive
  — Track B's own quality gate already covers unprofitable names.

  An EQ failure has **two readings**, and the ratio's arithmetic cannot tell
  them apart. The bad one is accrual rot: reported profits that never become
  cash because revenue was recognized aggressively or receivables are
  ballooning. The benign one is heavy reinvestment: a company pouring cash
  into growth capex and working-capital build (fabs, datacenters, inventory
  ahead of demand) depresses adjusted FCF for reasons that have nothing to do
  with accounting quality — NVDA (~0.76) and TSM (~0.58) fail the gate this
  way. The threshold never moves, but when cumulative capex over the same
  3-year window exceeds **15% of revenue**, the rejection carries an
  informational note — *"EQ shortfall may reflect capex intensity, not
  accruals"* — and the capex/revenue figure is exported, so a failed name can
  be re-judged by a human with the right frame instead of being mistaken for
  an accounting red flag.

**Multi-year consistency gate.** Optional durability check over annual history
(`--consistency-years N`, default 3) layered on a snapshot qualifier:

- **Track A** — Rule of 40 across the last *N* windowed years. `--consistency-mode`
  picks the rule: **`strict`** (≥ 40 every year) or **`trend`** (the default —
  passes if the latest year is ≥ 40, the *N*-year mean is ≥ 30, and there's no
  lumpy collapse below 25 from a higher prior year; a soft launch year is
  forgiven). Trend rewards a durable trajectory without punishing one dip.
- **Track B** — adjusted FCF > 0 in every available year (mode-independent).
- Too little history → the name is set aside as `INSUFFICIENT_HISTORY`, reported
  separately rather than silently passed or failed.

When multiple gates fail, a balance-sheet failure is definitive and takes
precedence over the history checks in the verdict.

**Watchlist — quality passes, valuation fails.** The most common screening
outcome for a genuinely great company is "wonderful business, wrong price".
A name that clears **every quality gate** (its would-be track, the
balance-sheet gates, earnings quality, and the consistency gate) but fails
**only** the valuation filters (P/S guardrail and/or a computable-but-failed
PEG) is classified `WATCHLIST` instead of being discarded — reported in its own
section and export rows with the **valuation-pass price** (`unlock_*_price`):
where P/S and PEG would pass at today's consensus estimates; recomputed each
run; **not a price target** (D10). It is the traded price scaled by
`ceiling / current value`: the price at which P/S would equal `0.5 × growth%`
(and, where PEG was the blocker, the price at which PEG = 2.0), shown with the
% move from today's price (`unlock_*_pct`). Both metrics scale linearly with
price, so this is exact for ADRs and foreign filers too (D20). Consensus growth
for high-growth names tends to be revised down, so treat it as a moving line,
not a destination. Boundaries: a name failing quality **and** valuation
stays plain rejected; zero/negative growth → `N/A` (a cheap price can't
fix a shrinking company — it must re-qualify on quality first). `WATCHLIST`
names are never in the shortlist.

**Needs data — "PEG untestable" is not "PEG failed".** A profitable name must
clear PEG on Track A, but some names carry no usable consensus estimates —
missing (unsponsored ADRs are the classic case: Keyence/KYCCF in the live Japan
run), non-positive, or quoted in another currency than the price (ASML's EUR
estimates against its USD listing; conversion is #46).
Rejecting them would conflate a failed test with an unadministrable one, and
no price movement can fix missing estimates. So a name whose **only** blocker
is an uncomputable PEG — profitable, and every *testable* gate passing (P/S
included, plus the same balance-sheet / earnings-quality gates a `WATCHLIST`
candidate must clear; *insufficient* history is tolerated as one more missing-
data condition, since unsponsored ADRs pair thin estimates with thin history,
but a real consistency **failure** still rejects) — is classified
`NEEDS_DATA`: its own report
and export section, never in the shortlist, with the actual cause and the
pointer that verified `forward_pe` (= price / FY1 consensus EPS) and
`forward_eps_growth` (= 100 × (FY1 / FY0 − 1)) in `overrides.json` complete the
screen — and, when the Yahoo market cap looks wrong (unsponsored OTC ADRs
routinely do; Keyence/KYCCF showed P/S 0.1 against a mid-single-digit sales
multiple on the listed line), a verified `market_cap` too. Completing PEG
against a fictional cap would finish the screen against a fictional valuation.
Boundaries: a *computable* failed PEG keeps its normal fate
(`WATCHLIST`/`REJECTED`); consensus EPS growth ≤ 0 is a failed PEG and plain
`REJECTED` (no price fixes shrinking earnings, so never `WATCHLIST`), unless
consensus FY0 carries one-off items of at least 10% of FY0 (street actual minus
normalized EPS over the reported FY0 quarters, for US issuers whose street EPS is
GAAP EPS; adjusted-EPS consensus excludes one-offs already; D19): then PEG
is untestable whatever the growth sign, and the `NEEDS_DATA` entry lists what to
verify, the PEG if confirmed ("not worth checking" when it would still fail)
and the overrides.json lines to paste; a name that also fails P/S or any quality gate stays
plain rejected — more estimate data could not have saved it; Track B is
untouched (PEG is structurally N/A there). Five-letter OTC ADR tickers (ending
in `Y` or `F`) also carry the informational `otc_adr_data_suspect` flag —
Yahoo caps/statements for those lines are routinely broken; the flag never
gates.

**IPO seasoning.** A name listed within the last 12 months
(`--ipo-seasoning-months`, `0` disables) is set aside as `RECENT_IPO` — never
in the shortlist, reported in its own section like `INSUFFICIENT_HISTORY`.
Recent IPOs structurally break the methodology's inputs (no history for the
history gates, SBC/dilution distorted by the offering, lockup expirations
scheduling known supply shocks), and the long-run base rates for IPO-year
buyers are hostile (Ritter). When the source exposes no first-trading date it
is **not guessed**: the name is screened normally and flagged
`ipo_date_unknown`. A listing date more than 10 days away from the first bar of
Yahoo's price history counts as unknown too.

**Delisted names.** Yahoo keeps serving a delisted company's statements and its
last price. A name with no quote or price bar in the 10 days before the run is
"could not source" (`no recent price from yfinance …: may be delisted`).

**Gross-margin level & stability (advisory).** Gross margin is where pricing
power shows up first: a high *and stable* margin through cycles means customers
keep paying up and competitors can't force discounting. Each snapshot qualifier
reports its latest gross margin and the stddev across up to 10 annual years
(`GM% (σ,y)`); GM ≥ 40% with stddev < 5pp over ≥ 5 years earns the
`pricing_power` tag. Names that don't report cost of revenue (banks, insurers)
are marked `gm_not_applicable` — never guessed. Advisory only, **not** a gate:
hard-gating on GM would double-punish semis/industrials that can be excellent
businesses at structurally lower margins.

**Cyclical flag (informational).** At a cycle peak, trailing profits are at their
best and P/E, PEG and P/S all look cheapest, exactly when the risk is highest. A name
is tagged `CYCLICAL` when its gross margin swung by 5 points or more (stddev over the
newest 3 fiscal years; about the top 5% of QQQ and SPY names). Flagged PASS, WATCHLIST
and NEEDS_DATA names get their own report section, which says where the margin stands:

- *at its highest on record*: trailing profits may be near a cycle peak;
- *below its high of X% (FY)*: profits may already be falling, while trailing figures
  still look cheap.

"On record" means the years the provider returns, usually 4 on Yahoo; an older year with
no known margin shows as `N/A` in the note. An earlier net loss followed by a record
profit is added as a detail. The export has `cyclical` and `gm_stddev_3y`, and its header
names the flagged names. If any of the newest 3 years has no cost of revenue, the flag is
`N/A`, never guessed.

**Not flagged doesn't mean not cyclical.** LRCX, ASML and KLAC are cyclical but have
stable margins, so they are missed. The reverse also happens: a young company whose
margins rise as it scales can be flagged. The flag **never** changes pass/fail, track
or ranking (D3).

**Concentration (informational).** One line under the shortlist, also in the export
header, says how many PASS names share a sector or industry label, for example
`Technology 6 of 11; shared industries: Computer Hardware 2 (SNDK, STX)`. It counts
labels only, so it can't show names in different industries that depend on the same
customers or spending.

**Fragility (informational).** How far the numbers behind a PASS or WATCHLIST verdict can
move. The report has one line per name, and the export has the figures for every screened
name:

| Figure | What it says | Marked `check` when |
| --- | --- | --- |
| PEG cushion | how much the average FY1 EPS estimate can fall before PEG exceeds 2, with price and FY0 unchanged | never |
| PEG at low / average / high | PEG if the lowest or highest analyst is right | never |
| Tax rate | tax / pretax income, on the same TTM or annual basis as the rest | below 5%, negative included |
| Last-quarter SBC | SBC as % of revenue, beside the TTM figure | 1 point or more above TTM |
| Receivables | change in receivables as % of quarterly revenue, against the year-ago quarter | up 10 points or more |

- **Failing PEG at the lowest estimate is normal.** About two in three names that pass PEG
  do, and that figure rests on one analyst. The cushion separates names better.
- **For a `CYCLICAL` name, a large cushion doesn't make the estimate itself safe.** Near a
  cycle peak the whole consensus can be wrong at once, by far more than the cushion.
- `EPS falls` means the estimate is at or below FY0, so there is no growth and no PEG.
- A low tax rate has ordinary causes (REITs, past losses). The question is whether it lasts.
- Last-quarter SBC can be seasonal, because revenue is.
- A missing input reads `not available`, never a guess. A name on the annual basis has no
  last-quarter figures.

The export also has the change in the average FY1 estimate over 30 and 90 days
(`eps_fy1_rev_30d_pct`, `eps_fy1_rev_90d_pct`). None of this ever changes pass/fail, track
or ranking (D31).

**ROIC history (advisory).** A single year's ROIC is noisy — one restructuring
charge or a cyclical margin peak can swing it violently. Alongside the snapshot
gate above (unchanged), each snapshot qualifier also gets the **median** ROIC
over up to the last 10 annual periods, plus the year count actually used
(e.g. `ROIC Med(y)` shows `18.2 (7y)`). A year missing operating income, or with
non-positive invested capital, is skipped rather than fabricated. Median ≥ 15%
over ≥ 5 usable years earns the `roic_durable` tag — evidence of a moat wide
enough to survive one bad year, not a rounding error. This is purely
informational: it never changes `passed`, `track`, or ranking.

One honest blind spot, by construction: companies with **negative or near-zero
equity** (usually from aggressive buybacks — BKNG is the canonical example)
have non-positive or tiny invested capital, so their ROIC renders `N/A` or an
unstable, meaninglessly huge median. That is the metric being truthful about
its own denominator, not a bug: ROIC measures returns on the capital actually
employed, and a balance sheet that has bought back its equity base has removed
the denominator. Read such names on the other quality evidence instead.

**Entry timing (informational).** The screen answers "what is worth owning" —
deliberately not "when to buy". But the downstream workflow applies an
anti-FOMO entry rule, so each name carries two timing columns from
**split/dividend-adjusted** price history (yfinance `history(period="max",
auto_adjust=True)` closes — raw closes would make any splitter's ATH
meaningless): distance from the all-time high (`ATH%`) and the trailing
3-month total return (`3M%`). A 3-month return above **+50%** while within
**20% of the ATH** earns the `HOT` tag — a *patience* case, never a rejection.
Listings younger than 3 months show `N/A` (no return exists, none is invented),
and the export records how many years of history the ATH actually covers.
**Strictly informational — never affects pass/fail, tracks, or ranking.**

Survivors are ranked by Rule of 40 (desc), tie-broken by PEG (asc), then P/S
headroom.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Requires Python 3.11+. The default provider is **yfinance**, which needs **no API
key**.

## Usage

```bash
# Default: screen the Nasdaq-100 via yfinance (no key needed); the constituent
# list in holdings/qqq-holdings.csv refreshes itself when older than 14 days
python -m etf_screen.cli --universe qqq

# Cheap validation against an explicit ticker list
python -m etf_screen.cli --provider yfinance --tickers MSFT,GOOGL,CRWD

# Offline / deterministic demo
python -m etf_screen.cli --provider mock --tickers MSFT,GOOGL,CRWD

# Screen the S&P 500 instead, throttling requests
python -m etf_screen.cli --universe spy --throttle 1 --limit 50

# Monthly routine: QQQ and SPY as one de-duplicated run; mid caps quarterly
python -m etf_screen.cli --universe qqq,spy --throttle 0.5
python -m etf_screen.cli --universe mid --throttle 0.5

# Strict durability and a snapshot-only baseline (no history gate)
python -m etf_screen.cli --universe qqq --consistency-mode strict
python -m etf_screen.cli --universe qqq --consistency-years 0
```

Flags: `--provider {yfinance,fmp,mock}` · `--universe {qqq,arkk,spy,mid|sp400}[,...]` · `--holdings PATH`
· `--max-holdings-age DAYS` (default 14) · `--allow-stale`
· `--tickers a,b,c` · `--tickers-file PATH` · `--limit N` · `--refresh` (ignore cache) · `--no-cache`
· `--throttle SECONDS` · `--overrides PATH` · `--export {csv,md}` · `--out PATH`
· `--sector-context` · `--rank {rule40,sector-relative}`
· `--consistency-years N` (default 3; `0` bypasses the history gate)
· `--consistency-mode {strict,trend}` (default `trend`)
· `--ipo-seasoning-months N` (default 12; `0` disables the RECENT_IPO set-aside).

### Sector context (informational)

Absolute thresholds compare every name to the same yardstick, but a P/S that is
cheap for software is expensive for a utility. To read a name *relative to its
peers*, the screen annotates each result with its **sector median** for the key
metrics and adds a **Sector** column to the table and export.

- `--sector-context` prints a verbose "compare like-with-like" view — each
  survivor's `P/S`, `PEG`, and `Rule of 40` next to its sector median — plus a
  per-sector summary (`#names`, median Rule40 / P/S / PEG).
- A sector median is only computed when the run has **≥ 5 evaluable peers** in
  that sector; smaller sectors (and `Unknown`-sector names) are marked *"too few
  peers"* rather than guessed. Small universes (e.g. ARKK) will show many such
  sectors — that is expected, not a bug.
- `--rank sector-relative` re-orders the survivor list by within-sector
  attractiveness (Rule of 40 above its sector median, P/S below it).

> Sector context is **informational only**. It never changes a pass/fail
> verdict, track routing, or which names survive — the four filters and two
> tracks remain the sole gates. A regression test proves verdicts are identical
> with and without it. (The sector and industry *labels* do decide one thing, before
> any gate: whether a balance-sheet financial is screened at all.)

**Financial Services caveat (informational).** Payment networks, exchanges, data firms
and insurance brokers are screened, with an annotation: *"Financial Services name
screened as fee-based (D2); client or clearing balances can distort cash flow and
leverage."* It surfaces in the console and export and **never** changes a verdict.
Balance-sheet financials such as COF and AMP are not screened at all: see
[Balance-sheet financials](#methodology).

### Data health (informational)

Every run prints a **Data health** block under the header and writes the same lines to
the export header. Facts are always listed: the age of the constituent list, skipped
names grouped by cause, values assumed to be 0 (with any PASS or WATCHLIST name that
relies on one), names whose applicability or revenue could not be checked, how many names had their revenue corrected, how many are on TTM or annual figures and why, where the growth
figure came from, and what the SEC fill did. A `WARNING` marks a pattern that suggests
a sourcing problem rather than a company problem, such as two names skipped for the same
unusual cause, most names skipped for one cause (Yahoo probably changed: check the yfinance version), a shortlisted name with no industry label, or one sector holding most of the INSUFFICIENT_HISTORY names. A warning
means "look here": it never changes a verdict, a track or the ranking.

### Exporting

`--export {csv,md}` writes the **full** result set — survivors, rejected, *and*
skipped — with every metric, the track label, the rejection/skip reason, and the
confidence/basis flags, in addition to the console output. A provenance header
(provider, source, as-of, run date) is included as CSV comment lines or a
Markdown header block. Exports land in `results/` by default (git-ignored,
regenerable point-in-time snapshots) as
`results/etf_screen_<universe>_<YYYY-MM-DD>.<ext>` — override the full path with
`--out`. Committed, curated example runs live under [`examples/`](examples/).

```bash
python -m etf_screen.cli --universe qqq --export csv
python -m etf_screen.cli --tickers MSFT,GOOGL,CRWD --export md --out shortlist.md
```

### Manual overrides

When the provider is missing or wrong about a value (e.g. a real SBC figure you
looked up), supply verified numbers in a **git-ignored** `overrides.json` keyed by
ticker. Overrides take precedence over the provider, and any name they touch is
flagged `manual override`. A partial override patches individual fields; a
*complete* override can even rescue a name the provider skipped entirely.

```json
{
  "CEG": { "name": "Constellation Energy", "sbc_ttm": 120000000 }
}
```

Overridable fields: `name`, `revenue_ttm`, `revenue_ttm_prior`, `ocf_ttm`,
`capex_ttm`, `sbc_ttm`, `diluted_shares_now`, `diluted_shares_prior`,
`market_cap`, `forward_pe`, `forward_eps_growth`, `net_income_ttm`, and the
balance-sheet lines `total_debt`, `cash_and_equivalents`, `goodwill`,
`total_assets`, `operating_income`, `total_equity`. Point `--overrides` elsewhere
to use a different file.

### Example output (mock)

```
==============================================================================
etf-quality-screen v0.1.0  |  run 2026-06-17
Provider : mock
Universe : explicit (3 tickers)
Source   : explicit --tickers
As-of    : 2026-06-17
==============================================================================

Phase-1 elimination counts
  screened        : 3
  evaluated       : 3
  could not source: 0
  passed          : 1
  rejected        : 2
  rejected by balance-sheet gate (names may fail more than one):
    Leverage >3x  : 0
    Goodwill >40% : 0
    ROIC <10%     : 0
    Earnings qlty : 0
  consistency gate: 0 demoted, 0 insufficient history (3-yr window)
  ...

Shortlist (1 names) — ranked by Rule of 40

  #  Ticker  Company        Sector      Track    Growth%  AdjFCF%  Rule40   P/S  ...  NetDebt/FCF  GW/Assets%  ROIC%  ROIC Med(y)  EQ(y)  Rule40 Hist
---  ------  -------------  ----------  -------  -------  -------  ------  ----  ---  -----------  ----------  -----  -----------  -----  --------------
  1  CRWD    CrowdStrike…   Technology  Track B     45.8     13.7    59.5  22.9  ...          0.0           2  -25.0  N/A          N/A    [63.8 -> 59.5]

Why survivors passed:
  CRWD (CrowdStrike Holdings,…): Track B (Rule40 59.5, P/S 22.9 vs guardrail 22.9, SBC 14.3%)
```

(The real table also carries the `Dil%`, `SBC%`, and `PEG` columns between `P/S`
and the balance-sheet block — elided as `...` here for width.)

## Reading a result

The screen now has enough states that output literacy *is* the user interface.
This run of the full mock universe produces every one of them:

```bash
python -m etf_screen.cli --provider mock \
    --tickers MSFT,GOOGL,CRWD,DURABLE,MOAT,LEAKY,FRESH,OPAQUE,DECEL,NEWLY,BURN,ROLLUP,LEVERED
```

**A clean pass, fully annotated — MOAT.** Walk it through every layer:

1. *Pre-revenue firewall*: revenue is positive → proceed.
2. *IPO seasoning*: no recent listing date → proceed.
3. *Routing*: GAAP-profitable → Track A only.
4. *Four filters*: Rule 40 = 69.3 (growth 33.3% + adj FCF margin 36.0%) ✓ ·
   P/S 6.0 vs guardrail 16.7 ✓ · SBC 4.0% ✓ · PEG 1.56 ✓ → snapshot Track A.
5. *Balance-sheet gates*: net cash (`NetDebt/FCF 0.0`) ✓ · goodwill 2% of
   assets ✓ · ROIC 31.4% (advisory here — trend mode) ✓.
6. *Earnings quality*: `EQ(y) N/A` — its mock history carries no net-income
   line, so the gate honestly reports "not applicable" instead of guessing.
7. *Consistency (3-yr trend)*: `Rule40 Hist [51.3 -> 48.1 -> 50.3]` — latest ≥
   40, mean ≥ 30, no collapse → PASS.
8. *Advisory annotations*: `ROIC Med(y) 28.6 (6y)` → **roic_durable** (median ≥
   15% over ≥ 5y); `GM% 75.0 (σ0.1, 6y)` → **pricing_power** (≥ 40%, stable,
   ≥ 5y). Tags appear on its "why it passed" line.
9. *Entry timing*: `ATH% / 3M%` are `N/A` (no mock price data for this name) —
   reported as unknown, never invented.

**The watchlist case — MSFT.** Quality is never the problem: profitable, Rule
40 = 48.2, clean balance sheet, trend consistency passes. But `P/S 12.7 >
guardrail 7.8` and `PEG 2.3 > 2.0` — valuation is the *only* blocker, so
instead of vanishing into the rejected pile it lands here:

```
WATCHLIST (1) — wonderful business, wrong price; ...
  MSFT (Microsoft Corporation): P/S = 12.7 (> guardrail 7.8); PEG = 2.3 (> 2.0);
  profitable, Track B barred -> valuation-pass price: P/S $256.64 (-38%), PEG $365.07 (-12%)
```

Read the valuation-pass prices as where the valuation filters would clear at
today's consensus: below ~$257 the P/S guardrail clears; below ~$365 PEG
clears. Both must clear for a pass, so the *binding* one is the lower. They are
recomputed each run (estimates move) and are not price targets (D10).

**The seasoning case — FRESH.** Would pass Track A on its numbers, but it
listed ~4 months ago, so it is set aside — not rejected, not passed:

```
RECENT_IPO (1) — listed within the last 12 months; ...
  FRESH (Fresh Listing Inc.): listed 2026-03-10
```

**Every other terminal state in the same run:**

| Name | Verdict | Why |
| --- | --- | --- |
| DURABLE, DECEL | PASS (Track A) | DECEL's dip year (33.6) is forgiven by `trend`; it fails under `--consistency-mode strict` |
| CRWD | PASS (Track B) | PEG genuinely N/A; also tagged **HOT** (+58% in 3 mo, 5% off ATH) — a patience flag, not a rejection |
| OPAQUE | NEEDS_DATA | every testable gate passes but PEG has no estimates to test — supply `forward_pe` (and a verified `market_cap` if the Yahoo cap looks wrong) via `overrides.json` |
| GOOGL | REJECTED | Rule of 40 = 33.0 — a quality fail, so no watchlist candidacy |
| LEAKY | REJECTED | earnings quality: 3-yr AdjFCF/NI = 0.67 < 0.8 — profits not becoming cash |
| ROLLUP / LEVERED | REJECTED | goodwill 60% of assets / Net Debt 3.7× FCF — balance-sheet gates |
| BURN | REJECTED | a negative adjusted-FCF year in the Track-B consistency window |
| NEWLY | INSUFFICIENT_HISTORY | cleared the snapshot, but 2 of 4 required annual years |

## Example runs

Four real runs are checked in under [`examples/`](examples/) (QQQ refreshed
2026-07-14; others 2026-07-11; all with `--consistency-years 3`):

- **[QQQ (Nasdaq-100)](examples/qqq-2026-07-14.md)** — the flagship full-universe
  run against the 2026-07-09 Wikipedia snapshot (103 tickers, including SPCX):
  3 survivors + 2 watchlist. Regenerate it with `--universe qqq`, which keeps
  `holdings/qqq-holdings.csv` fresh (see below).
- **[SPY (S&P 500)](examples/spy-2026-07-11.md)** — the widest run (~500 names);
  the same fixed gates at scale.
- **[Israel tech ADRs](examples/israel-tech-adr-2026-07-11.md)** — a curated
  `--tickers-file` thesis list (`--sector-context`); GLBE passes Track A, CHKP
  lands on the watchlist.
- **[Japan automation ADRs](examples/japan-automation-adr-2026-07-11.md)** —
  another thesis list; Keyence (KYCCF) is the live `NEEDS_DATA` case — a
  profitable name whose only blocker is an untestable PEG (no forward estimates
  on the OTC F-share), with `otc_adr_data_suspect` set.

Each doc carries a provenance header, the ranked shortlist, the sector-context
view, and the full result set (collapsed). They are point-in-time snapshots —
the header records exactly which data produced them.

**Refreshing the QQQ example.** `--universe qqq` refreshes
`holdings/qqq-holdings.csv` (git-ignored) when it is missing or older than 14 days:

```bash
.venv/bin/python -m etf_screen.cli --universe qqq \
  --consistency-years 3 --sector-context \
  --export md --out examples/qqq-$(date +%F).md
```

## Data providers

### yfinance (default, free, no key)

Backed by Yahoo Finance. **Known limitations — handled honestly, never papered
over:**

- **One accounting basis per company.** When Yahoo exposes a full trailing
  twelve months of *both* income and cash-flow quarters, every level metric
  (revenue, OCF/capex/SBC, net income) is a true TTM sum of the newest four.
  Yahoo caps quarterly statements at ~5 columns (observed 2026-07), so the
  *prior-year* TTM — quarters 5–8 — is usually unpublished. **Growth** (for
  both the Rule of 40 and the P/S guardrail, D22) uses a true TTM pair whenever
  one exists: 8 quarters, or a fiscal year ending at the newest quarter.
  Otherwise it is the mean of the latest fiscal year's growth and the newest
  quarter's YoY. All four are raw sourced lines, and the case is flagged
  `estimated TTM growth`. On 49 names this was closer to SEC true-TTM growth
  than either alone. The quarter YoY is also exported as `growth_quarter_yoy`
  (informational). A name without both pairs falls back to the honest **annual**
  basis — revenue *and* OCF/capex/SBC all from the latest fiscal year — so
  growth, FCF margin, SBC%, and Rule of 40 share one base. The basis used is
  shown on each name and flagged `low-confidence` when annual. Missing
  quarterly capex (or SBC the annual statement reports), typical of foreign
  filers, also forces the annual basis. Market cap is converted to the
  statement currency before P/S when the two differ (D18).
- **Yahoo's revenue row is cross-checked** (D27). Since December 2026 Yahoo serves
  revenue under new codes that are wrong or defined differently for some names. When it
  differs by more than 1% from Cost Of Revenue + Gross Profit in any period, the name
  uses that sum in every period. The annual basis uses only fiscal years with both
  revenue and operating cash flow, and a missing Operating Cash Flow row is Free Cash
  Flow minus (negative) capex. Every repair is flagged in `low_confidence`. Needs
  `yfinance>=1.9.0`.
- **A quarter missing from Yahoo's window is filled from SEC filings** (D25).
  Every TTM line reads one dated, gap-free window of quarters (D23). When Yahoo
  has a hole in it, the screen takes that quarter's value from the company's
  10-Q / 10-K XBRL facts (SEC companyfacts) instead of falling back to a stale
  annual figure. Only filed values are used, filed on or before the run date:
  - a direct 3-month fact;
  - otherwise two year-to-date facts subtracted, such as 6M − 3M or, for a
    fiscal Q4, the 10-K year minus the 9-month YTD;
  - diluted shares only from a direct 3-month fact, never derived.

  A line fills only when SEC agrees with Yahoo within 1% on the quarters Yahoo
  does report, and every filled cell is flagged in `low_confidence`. This applies
  to US filers (statements in USD) only. If SEC lacks the fact or the request
  fails, the D23 annual fallback stands; the name is never skipped. The fill needs
  a contact `SEC_USER_AGENT` (SEC fair-access policy), e.g. in the git-ignored
  project `.env`, which the CLI reads without overriding the shell:

  ```bash
  echo 'SEC_USER_AGENT="Your Name your.email@example.com"' >> .env   # never commit
  ```

  Without it, gaps stay on the annual fallback, with a note.
- **SBC may be absent.** If the cash-flow statement is retrieved but has no SBC
  line, SBC is treated as 0, the name is flagged `sbc_assumed_zero`, and it is
  listed in a dedicated "SBC assumed 0" review section (utilities/staples like CEG
  genuinely report ~0). The zero applies only to a company that doesn't report
  SBC: the name is "could not source" if it reported SBC recently and the value is
  missing (D29), or if the cash-flow statement can't be retrieved at all. Supply a
  verified figure via `overrides.json` to resolve it.
- **Balance sheet, same discipline.** Cash, total assets, and total equity are
  required (their absence skips the name); goodwill and total debt are treated as
  0 when absent and flagged (`goodwill_assumed_zero` / `debt_assumed_zero`); a
  missing operating-income (EBIT) line just makes ROIC advisory rather than
  guessing it. If Yahoo exposes no balance sheet at all, the name is skipped.
- PEG inputs come from Yahoo's `earnings_estimate` consensus table (`0y` /
  `+1y` averages and currency), not `forwardPE` / `trailingEps`. The raw
  `eps_fy0`, `eps_fy1`, `estimate_currency` and `fy1_analysts` are exported. A
  failed estimates request leaves PEG untestable; it never skips the name. The
  lowest and highest FY1 estimates and `eps_trend` feed the fragility figures only.

### FMP (optional upgrade — requires a paid tier)

`FMPProvider` implements the FMP v3 REST endpoints (quarterly statements, quote,
analyst estimates). It is **not required** for any default workflow. To use it:

```bash
export FMP_API_KEY=your_key_here     # never commit this
python -m etf_screen.cli --provider fmp --tickers MSFT,GOOGL,CRWD
```

FMP fundamentals require a **Starter/Premium** plan. On a free key the statement
endpoints return `403`; the provider fails with a clear message naming the
endpoint and the tier needed — it does not silently fill gaps. Last-quarter SBC,
receivables and estimate revisions read `not available` on FMP.

### Mock

Canned data for offline runs and the test suite.

## Constituents

`constituents.resolve(etf)` resolves holdings **key-lessly** and never uses a
stale list silently (D26):

- **`qqq`, `arkk`**: read `holdings/<etf>-holdings.csv`. When the file is missing
  or older than `--max-holdings-age` (default 14 days), it is downloaded,
  validated, and swapped in atomically, with the old file kept as `.bak`.
  - Age comes from the file's own as-of date, else its modification time, never
    today.
  - ARKK comes from ARK's public holdings CSV.
  - QQQ comes from Invesco's own holdings API. If that fails, the Nasdaq-100
    index list (Nasdaq API) is tried, and labelled as the index list; QQQ fully
    replicates the index.
- **`spy`**: a live Wikipedia fetch, labelled "page freshness not verified",
  with a 495–510 count check.
- **`mid`** (alias `sp400`, S&P 400 mid caps): the same kind of live Wikipedia
  fetch, with a 395–410 count check and no bundled fallback.
- **Any failure exits non-zero** with manual download steps. The bundled static
  QQQ list (or an old file) is used only with `--allow-stale`, and is marked
  STALE on the Source line and in the export header.

URLs and the manual steps are in [`holdings/README.md`](holdings/README.md).

### Several universes in one run

`--universe qqq,spy` screens the union once: each name is fetched a single time,
even when it sits in both indexes. Share-class spellings are normalized first
(`BRK.B` and `BRK-B` are one name; `GOOG` and `GOOGL` stay two).

- Every name is tagged with the universes it belongs to: a `Univ` column in the
  shortlist (and a `[qqq;spy]` tag on watchlist and needs-data lines), and a
  `universes` column in the export, e.g. `qqq;spy`.
- The header lists each universe's source. If any one universe cannot be
  resolved, the whole run fails; with `--allow-stale`, a stale part marks the
  whole run STALE.
- `--limit N` counts unique names, in first-seen order.
- The default export file is `etf_screen_qqq+spy_<date>.<ext>`.
- Membership never changes a verdict or the default ranking. Sector medians,
  though, are computed over the whole union, so `--rank sector-relative` and the
  sector-context columns can differ from a single-universe run.

### Screen any ETF from its holdings CSV

Built-in universes cover QQQ, ARKK, SPY and the S&P 400 (`mid`). For **any other ETF** — including actively
managed funds with no clean index table, like ARKK — download the issuer's
holdings CSV (ARK, iShares, SSGA/SPDR, Vanguard, Invesco all publish one) and
point `--holdings` at it:

```bash
python -m etf_screen.cli --holdings ~/Downloads/ARK_INNOVATION_ETF_ARKK_HOLDINGS.csv \
    --sector-context --export md
```

The loader is generic: it finds the ticker column by name (tolerating preamble
rows above the header) and discards anything that isn't a ticker — blank rows,
footer disclaimers, cash and derivative lines. Provenance (`as-of` date, fund
name) is read from the file's own columns when present, so the run is properly
dated. No network, no API key, no per-issuer configuration. Precedence is
`--tickers` > `--tickers-file` > `--holdings` > `--universe`.

### Curated ticker-list files (`--tickers-file`)

Universes should follow *theses*, not flags on a map. Scanning whole foreign
exchanges multiplies data-quality problems (thin yfinance fundamentals for
non-US listings) for negligible shortlist yield, so coverage is extended
through deliberate, hand-curated lists instead — plain text, one ticker per
line, `#` comments allowed:

```bash
python -m etf_screen.cli --tickers-file universes/israel-tech-adr.txt
```

Two starter lists are committed under [`universes/`](universes/), each with a
header comment stating its thesis:

- **[`israel-tech-adr.txt`](universes/israel-tech-adr.txt)** — US-listed
  Israeli tech (cybersecurity, SaaS, semis). All primary/dual US listings, so
  the data is US-filing quality.
- **[`japan-automation-adr.txt`](universes/japan-automation-adr.txt)** —
  Japanese factory-automation/robotics ADRs. Mostly unsponsored OTC listings:
  expect a high "could not source" rate and assumed-0 flags — that trade-off
  is documented in the file itself and is the tool being honest, not broken.

Duplicates are dropped with a note; an empty file is a loud error, never a
silent empty run; a junk line raises with its line number (a typo in a
hand-curated file should fail, not screen the wrong universe).

> Holdings files are point-in-time snapshots and (for active funds) change often
> — the export header records exactly which file and as-of date produced a run.

## Integrity

The screen **never invents numbers.** Missing or blocked data → the name is
skipped and listed under "could not source." A short (or empty) shortlist is an
acceptable, expected result for a strict screen — thresholds are never loosened
to populate the table.

That integrity is about *faithfully reporting what the sources say* — it is not a
guarantee the underlying data is correct. As noted up top, this is an educational
screening tool, **not investment advice**; verify independently before acting on
any output.

## Using the tool well (and its limits)

**What it is.** A GARP / quality-growth **first-pass filter** — a way to narrow a
universe down to a handful of names that *warrant a closer look*. It is **not** a
strategy, a backtest, or a buy list. Surviving the screen is the start of the
work, not the end of it.

**A workflow that respects that:**

1. **Screen** a universe (QQQ, SPY, a ticker list) down to a shortlist.
2. **Do the fundamental due diligence** on each survivor. Is the growth durable
   or cyclical? Is there a real moat? Is a high Rule of 40 a one-off — a biotech
   milestone payment, a one-time licensing deal, a pull-forward — or a repeatable
   engine? The screen sees one trailing window; you have to supply the narrative.
3. **Read the trust flags.** The "could not source", "SBC assumed 0",
   "balance-sheet line assumed 0", `annual` basis, and `low-confidence`
   annotations tell you how much to trust each row. A pass built on assumed-zero
   SBC/goodwill or an annual-basis fallback is a softer pass.
4. **Use the sector context** to compare like-with-like (see above) — a
   capital-intensive name that looks expensive on an absolute P/S may be cheap
   for its sector, and vice-versa.
5. **Diversify.** The output skews toward high-beta growth; a shortlist is not a
   portfolio. Don't mistake five names that all pass the same growth filter for
   five independent bets.
6. **Size by risk, demand margin of safety.** The higher the multiple, the more
   has to go right and the more a position should be sized for being wrong.
7. **Accept the misses.** A disciplined screen will exclude some big winners —
   the hyper-grower at a nosebleed P/E, the turnaround that hasn't shown up in
   the trailing numbers yet. That is the *cost* of the discipline, not a flaw to
   tune away by loosening thresholds.

**Known biases and limits — know what the screen is structurally bad at:**

- **It favors asset-light, high-margin businesses.** Software and similar models
  clear the Rule-of-40 / FCF-margin bars easily; **capital-intensive** sectors
  (semis, utilities, industrials) are penalized because heavy capex compresses
  free cash flow. That is a real bias, not a verdict on business quality — the
  sector context exists partly to make it legible.
- **PEG is weak on the free provider.** Forward EPS growth from yfinance is a
  rough proxy (always flagged `low-confidence`), so the PEG filter and Track A/B
  split are softer than they look on the default provider.
- **The value/quality premium is regime-dependent.** It has gone through long
  droughts. A screen like this is better understood as *managing downside and
  avoiding overpaying* than as a guarantee of outperformance — it tilts the odds,
  it does not promise a result.

**Not investment advice.** Data may be stale or inaccurate; the methodology is
opinionated and incomplete by design. Verify every figure independently and
consult a qualified professional before any financial decision.

## Development

```bash
pytest -q          # over 800 tests (5 live-network, skipped unless RUN_LIVE_TESTS=1):
                   # acceptance fixtures, edge cases, data layer,
                   # basis consistency, SBC-assumed-0, overrides, export,
                   # sector context (incl. the verdicts-unchanged regression),
                   # the issuer-holdings-CSV loader, the multi-year consistency
                   # gate (strict + trend), the balance-sheet gates, the
                   # pre-revenue firewall, the ROIC-history annotation, the
                   # earnings-quality gate, the gross-margin annotation, the
                   # RECENT_IPO seasoning classification, the entry-timing
                   # annotations, WATCHLIST mode (incl. unlock-price math),
                   # the curated ticker-list loader, NEEDS_DATA, and the
                   # informational honesty flags (OTC ADR + Financial Services),
                   # and NOT_APPLICABLE for balance-sheet financials
flake8 etf_screen tests scripts
```

**Same-snapshot replay diff** (`scripts/replay_diff.py`, dev tooling, #78). A PR that
can change a verdict attaches its output. `snapshot` saves the raw Yahoo frames (plus
FX rates and the SEC facts the fill reads) under the git-ignored
`data/snapshots/raw/<date>/`. `diff` replays one snapshot through two git refs and
prints the status counts, every verdict flip with the values that caused it, the
names whose basis moved, and the names whose reasons or values changed under the same
verdict:

```bash
python scripts/replay_diff.py snapshot --universe qqq,spy        # ~518 names, resumable
python scripts/replay_diff.py diff --offline                     # newest snapshot, main vs HEAD
python scripts/replay_diff.py diff --b WORKTREE --tickers APH     # uncommitted edits
```

Each ref runs its own provider and screen code. Only `yfinance.Ticker` is stubbed, and
the date is pinned to the snapshot's. Snapshots are pickles of pandas frames, so they
need a compatible pandas; a portable format is a #16 decision. Blind spots: no price
history is stored (entry timing and HOT never change in a replay), and SEC facts are
cached trimmed to the concepts the snapshot-time code maps.

The acceptance fixtures in `tests/test_screen.py` lock in the validated
behavior — especially the `PriceyButProfitable` rejection that keeps the PEG
filter from being toothless.

## License

Copyright (c) 2026 Lioz Akirav. All rights reserved. The source is public for review
and reference. GitHub's Terms of Service allow viewing and forking on GitHub; no other
license to use, copy, modify or distribute it is granted. For any other use, contact
the author.
