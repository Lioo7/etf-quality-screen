# Decisions

Methodology and process decisions, with dates and reasons. The screening spec changes only through an entry here: a `spec-change` issue must update the tests that pin the old behavior and add or amend an entry in this file.

## D1 — PEG growth basis (2026-11-19)
Growth uses one earnings basis and horizon on both sides of the PEG ratio (expected: analyst-consensus adjusted EPS, current fiscal year to next). `PEG_MAX` stays 2; verdict flips are accepted. Reason: the current growth mixes GAAP trailing EPS with an analyst forward estimate, which inflates growth and yields implausibly low PEGs (Nov-19 SPY median 0.52).

**Definition (#5, 2026-11-20):** `PEG = (price / EPS_FY1) / (100 × (EPS_FY1 / EPS_FY0 − 1))`, where EPS_FY0 and EPS_FY1 are the analyst consensus averages for the current and next fiscal year. Untestable (→ NEEDS_DATA path, never 0 or a guess) when either value is absent, either is ≤ 0, the estimate currency differs from the price currency (ASML, CCEP, FER), or price is absent. FMP uses the same two figures from `analyst-estimates`. On the Nov-19 data the median PEG moves 0.50 → 1.43 (QQQ) and 0.52 → 1.70 (SPY); flips: QQQ ASML (currency guard), SPY seven energy/refining names (negative FY1 consensus). Evidence: `docs/investigations/2026-11-peg-basis.md`. Implementation: #6.

**Implementation decisions (#6, 2026-11-21):** (1) Consensus growth ≤ 0 (EPS_FY1 ≤ EPS_FY0, both positive) is a *failed* PEG: a profitable name is REJECTED ("consensus EPS growth ≤ 0"), never NEEDS_DATA and never WATCHLIST, since no price or extra data fixes shrinking earnings. NEEDS_DATA stays for absent, non-positive or currency-mismatched inputs. Reason: a failed test rejects; an unadministrable one asks for data. *Amended by D19 (#61):* growth ≤ 0 stays a failed PEG unless the one-off check shows consensus FY0 is distorted by one-off items; then PEG is untestable, whatever the growth sign. (2) Fewer than 3 FY1 analysts adds a low-confidence note, never a gate. (3) Currency mismatch stays untestable; conversion is #46. FMP estimate rows carry no currency, so FMP compares the profile's trading currency with the statements' `reportedCurrency` (missing → compute, flagged "estimate currency unverified"); an FMP fiscal year that has ended but is not yet reported shifts FY0/FY1 a year ahead, flagged. (4) The raw inputs `eps_fy0`, `eps_fy1`, `estimate_currency`, `fy1_analysts` are informational `Company` fields (#46 and the memo need them); `forward_pe` and `forward_eps_growth` stay the gate inputs, and the NEEDS_DATA hint names the cause and the basis for override values. (5) Cyclicals at an earnings peak still get low PEGs on this basis (SNDK, STX); that is for #15 and #20, not PEG tuning. Same-day live verdict diffs: see the #6 PR.

**Currency conversion (#46, 2026-11-22):** Supersedes the currency clause above for yfinance. When the estimate currency differs from the price currency, EPS_FY1 is converted at the newest daily close of the Yahoo FX pair (`EURUSD=X`), fetched once per pair per run; the rate and its timestamp go in `low_confidence`. Growth is a ratio and is not converted. The converted forward P/E must lie within 30% of Yahoo's own `forwardPE`, else PEG stays untestable ("currency/ADR basis mismatch", e.g. one ADR = 5 ordinary shares); no `forwardPE` to compare, or no FX rate, also stays untestable, never a guessed rate. `forwardPE` is only this cross-check, never a PEG input. The informational `eps_fy0` / `eps_fy1` stay in `estimate_currency`. FMP is unchanged (mismatch stays untestable): whether FMP's `analyst-estimates` share the problem is unverified, since the endpoint needs a higher FMP plan. Live 2026-11-22 on ASML, CCEP, FER and `universes/japan-automation-adr.txt`: all 4 mismatched names (ASML, CCEP, FER in EUR; OMRNY in JPY) became testable, none hit the sanity check; ASML moves NEEDS_DATA → PASS. The cache schema moves to v3 so pre-#46 entries (unconverted, untestable forward P/E) are refetched. ADR audit (2026-11-22, 16 names incl. 4:1–10:1 ADRs; table in PR #57): for the 9 converted names (PDD, BABA, JD, BIDU, NTES, ASML, CCEP, FER, OMRNY), an earnings-scale ratio independent of Yahoo's forward P/E (consensus FY0 EPS × FX × marketCap / price vs TTM net income) lay within 0.89–1.74 wherever computable, so no shared ADR-ratio error was found and no scale gate was added. Caveat: Yahoo's `forwardPE` matched the converted P/E to within 0.02% on all five CNY names, so it is derived from the same estimate table and catches FX errors, not a shared ADR-ratio error.

## D2 — Balance-sheet financials are NOT_APPLICABLE (2026-11-19)
Banks, insurers, brokers, asset managers and consumer lenders get `NOT_APPLICABLE`. Asset-light payment networks (V, MA) stay evaluable. Reason: for a balance-sheet business, operating cash flow includes loan and deposit flows, so FCF margin and Rule of 40 are not meaningful. A separate bank methodology is not planned; revisit only if one of these names is wanted for the satellite sleeve.

**Rule and implementation (#9, 2026-12-28).** `screen.applicability()` decides from the sector and industry labels right after the pre-revenue firewall, before any metric math. `NOT_APPLICABLE` wins over every status except `PRE_REVENUE` and is never ranked.
- **Not applicable:** Banks, Capital Markets, Asset Management, Mortgage Finance, Financial Conglomerates (added by #84: VOYA, total assets 22.2x revenue, the only QQQ, S&P 500 or S&P 400 name with that label on 2026-12-28) and every Insurance industry except brokers. "Brokers" above means securities brokers (Yahoo: Capital Markets).
- **Screened:** Financial Data & Stock Exchanges, Insurance Brokers, Shell Companies. Insurance brokers earn fees.
- **Credit Services** holds both lenders and payment networks, so total assets / revenue decides there: ≥ 3.0 is not applicable (COF 10.7, SYF 8.1, AXP 4.0), below is screened (PYPL 2.4, V 2.1, MA 1.6). The cutoff sits in the 2.4–4.0 gap of those six names.
- No per-ticker exceptions.

**Why not the ratio alone.** It fails both ways: PGR (1.4) and ALL (1.8) sit below V, CME (27.6) sits with the banks, and REITs and utilities score 5–16.

**Why exchanges stay.** CME's clearing balances inflate its assets, not its cash flow: annual operating cash flow was 1.05–1.14x net income in 2022–2025. Compare IBKR 7.6–16.1x, COF 1.9–11.3x and Citigroup −8.0 to 1.7x. COIN is the noisy exchange (0.6–7.1x, with a loss in 2022) and stays in without an exception. The informational note on these names mentions cash flow as well as leverage.

**A missing label is visible.** A lender that loses its label would silently return to PASS. When the sector, the industry or the ratio is missing, or a Financial Services industry is in neither list, the name is screened as before and carries `applicability not checked: <cause>`; the data-health block warns when it is PASS or WATCHLIST.

**Missing capex.** 13 covered names (JPM, BAC, AIG, …) have no capex line at Yahoo and used to be skipped. Capex is now unknown (NaN) for a covered name, never 0 and never read. The 8 REITs and VEEV with the same gap are still skipped. That gap is now 1.7% of names, so its health warning moves from 10% to 4%.

**Effect (2026-11-23 QQQ + SPY snapshot, 518 names).** 52 names become `NOT_APPLICABLE`: AMP and COF from PASS, BX and IBKR from WATCHLIST, APO from INSUFFICIENT_HISTORY, 34 rejected, 13 skipped. PASS 15 → 13, WATCHLIST 13 → 11, skipped 22 → 9; no other name changes.

## D3 — Cyclicality is an informational flag (2026-11-19)
Add an informational `CYCLICAL` flag only. Changing the trend-mode rule (e.g. median instead of mean) is deferred until the PEG fix lands and 2–3 runs show whether it is needed. Reason: a median rule would also drop young accelerating names (RDDT) that are not cyclical.

**The rule (#15, 2026-12-29).** `CYCLICAL` = gross-margin stddev over the newest 3 fiscal years ≥ 5.0 points. Chosen on the 2026-11-23 and 2026-12-28 QQQ + SPY snapshots, where the 95th percentile is 5.4. In December it flags 24 of 449 screened names; among PASS and WATCHLIST only SNDK, NEM and STX.

- **Why 3 years, not all of them.** The 4-year stddev also flags APP, whose oldest year still includes a business it later sold.
- **Why not "loss year, then record profit".** It also flags growth companies that turned profitable (APP, RDDT, PLTR). It is a detail in the note instead.
- **Why the flag doesn't require the margin to be at its high.** That would switch the warning off in the first down year. The note states the position instead: at the high, or below it.
- **Known misses.** Cyclicals with stable margins (LRCX, ASML, KLAC). Not flagged doesn't mean not cyclical. A missing cost of revenue in the newest 3 years means unknown, not "no".
- **Concentration line.** Counts PASS names by sector and industry label. A theme such as AI spending is never inferred.

## D4 — Universes come from issuer CSVs, never a silent stale list (2026-11-19)
The issuer CSV is the primary source for QQQ and ARKK, refreshed automatically when stale and validated. A run never uses a stale list silently; `--allow-stale` is explicit. Reason: Wikipedia's Nasdaq-100 page lost its constituents table and the tool fell back to a July static list with only a stderr warning.

## D5 — Scope: lean but portfolio-grade (2026-11-19)
CI, packaging and a skimmable README now; mypy deferred; the LLM memo is its own milestone after M1. Reason: keep a solo project small while keeping it presentable and green.

## D6 — Process: backlog in GitHub Issues (2026-11-19)
The backlog lives in GitHub Issues (one goal, evidence, scope, Done-when). `spec-change` issues update the pinning tests and add an entry here. No personal portfolio details in issues (public repo).

## D7 — LLM access (2026-11-19)
The memo feature (#18) uses a swappable backend: (a) the user's own signed-in Claude Code CLI (`claude -p`), personal use only, drawing from that user's plan limits; (b) OpenRouter (OpenAI-compatible key); (c) an Anthropic API key. Every user brings their own credential; no tokens or keys in the repo; CI uses recorded responses only. Anthropic's rules for programmatic use of subscriptions changed several times in 2026, so re-check the 'Use the Claude Agent SDK with your Claude plan' help article before relying on (a).

## D8 — No persona-agent layer (2026-11-19)
ai-hedge-fund-style agents are not integrated. They output buy/sell views, need their own paid data source, re-analyze the same numbers, and can't be evaluated against ground truth. Qualitative context comes from the audited context check (#25).

## D9 — Investor lenses (refines D8, 2026-11-19)
We build our own lens layer: checklists of publicly documented principles (Buffett/Munger, Lynch, Wood, a skeptic), structured, source-tagged, no buy/sell, plus a synthesis brief audited by an evaluator (#27, #28). D8 still holds for ai-hedge-fund itself: its code is not integrated, and its prompts may inform ours with MIT attribution.

## D10 — No LLM price targets or buy/sell calls (2026-11-20)
Valuation context (#29) and decision categories (#32) are deterministic, and the rules are written by the user; LLM layers explain them and never decide.

## D11 — No macro forecasts or news-sentiment signals (2026-11-20)
Macro enters as structural exposures (#25), and current events only as cited thesis-risk flags for final candidates (#31). Neither ever changes a verdict.

## D12 — Buy and sell discipline (2026-11-20)
No market timing and no bull/bear regime calls. Momentum and relative strength (#36) are informational context for staging entries. Selling is reviewed for the documented reasons (thesis wrong, company deteriorated, clearly better opportunity) through #32's review categories, never automated.

## D13 — Forward-tracking cadence (2026-11-20)
Screens run monthly (QQQ and SPY), by hand from a terminal via scripts/monthly_run.sh. Each run's snapshot is saved and never overwritten. Performance is computed on demand from price history; there is no daily process. Cloud schedulers aren't used (Yahoo limits cloud IPs, and a silent failure is worse than a reminder). Tracking counts from the first run after M1.

## D14 — Universe scope (2026-11-20)
Monthly runs cover the de-duplicated union of QQQ and SPY; S&P 400 mid caps run quarterly, after earnings seasons. Small caps and non-US direct listings stay out of the routine (data quality); they remain possible ad hoc via --holdings. Curated ADR lists run ad hoc.
S&P 400 comes from a live Wikipedia fetch under the D26 rules (#47). The standard monthly command is now `--universe qqq,spy`; mid caps (`--universe mid`) run quarterly.

## D15 — License (2026-11-21)
No license (all rights reserved) for now, to keep commercial options open. Opening later (MIT, AGPL, PolyForm Noncommercial) stays possible; closing after an open release is not. Copyright covers the code, not the documented method. External contributions would need a contributor agreement first. Dependencies are permissively licensed and impose no obligation to open the code.

## D16 — Sentiment, moving averages and cost basis are context, not signals (refines D11 and D12, 2026-11-21)
VIX, breadth and index drawdown are recorded in snapshots (#16), never used as signals (fear/greed indices show weak, unstable predictive power). Moving-average distance is an informational entry-timing column only (#36). The user's cost basis is never an input to screening or decision rules (disposition effect, Odean 1998). Valuation against a company's own history belongs to #29.

## D17 — Date format (2026-11-22)
ISO 8601 (YYYY-MM-DD) everywhere in code, data, caches, exports, file names and docs: unambiguous across locales, sorts chronologically, and parses natively. Human-facing report views (HTML, #49) display '10 Jul 2026'. Never use numeric DD/MM or MM/DD.

## D18 — Market cap in the statement currency; annual basis on missing quarterly capex or SBC (2026-11-22)
P/S divides market cap by revenue, so both must share a currency. Yahoo and FMP quote market cap in the trading currency, but foreign filers report in their own (PDD, BABA, JD, BIDU in CNY; ASML, CCEP, FER in EUR). When the two currencies are known and differ, market cap is converted into the statement currency at a same-run FX rate (`market_cap_converted`, noted in `low_confidence`); no rate means a skip, never a guess. An unknown statement currency changes nothing. A converted cap hid the unlock prices until #62 derived them from the traded price (ADR ratios make market cap / shares wrong); superseded by D20, which shows them. Separately, a quarterly capex gap, or a quarterly SBC gap while the annual statement reports SBC, moves the whole company to the annual basis (one basis, never mixed, `low_confidence` names the reason); SBC is never assumed 0 on TTM when the annual statement shows it. Thresholds and routing are unchanged. Run diff (QQQ, same raw Yahoo frames, 2026-11-22): no verdict changed among names that screened before; ABNB, APP and PDD went from skipped to screened.

## D19 — One-off items in consensus FY0 make PEG untestable (2026-11-22)
Street consensus FY0 EPS keeps one-off items for companies without adjusted EPS (GOOGL 2026: equity-securities gains on SpaceX; GEV: the Prolec remeasurement gain) and drops them for adjusted-EPS reporters. A gain inflates FY0 and understates growth (false rejection); a loss deflates FY0 and overstates growth (false pass). Rule: classify each FY0 quarter already reported by comparing street actual EPS (Yahoo `earnings_history`) with the statement's GAAP diluted EPS (match within 2% or $0.02). All quarters match → GAAP basis: embedded = Σ(street − normalized EPS), normalized = Morningstar `Normalized Income` / `Diluted Average Shares`; when |embedded| ≥ 10% of EPS_FY0 (`ONE_OFF_FY0_MAX`), PEG is untestable whatever the growth sign. All differ → adjusted basis: consensus excludes one-offs by construction, no check, no note. Mixed, or a statement contradicting itself (diluted EPS vs net income / shares off by more than 5% or $0.02; or normalized income far from net income without Total Unusual Items covering half the gap) → "one-off check unavailable (cause)", no verdict change. The informational `street_basis` (gaap / adjusted / mixed / unavailable) records the class and never gates. Structural reasons the check did not run (mixed basis, non-US issuer, FMP) are not repeated per name: one console line counts them and the export column `one_off_unavailable_cause` names them; data-problem causes keep a per-name note (518-name snapshot: 134 per-name notes → 33). A fired check takes the existing NEEDS_DATA path only where PEG was the sole blocker; gates are unchanged, nothing is auto-adjusted, and a user-supplied `forward_eps_growth` override turns the check off. NEEDS_DATA results carry a verification task (per-quarter breakdown, where to confirm, an if-confirmed PEG preview with "not worth checking" when it would still fail, and the overrides.json lines).

**Finding (#61):** street adjusted EPS is not Morningstar normalized EPS. Normalized income removes unusual items but still carries SBC and amortization, which adjusted EPS adds back, so comparing them measures recurring add-backs, not one-offs:

| Quarter | Street actual | GAAP diluted EPS | Normalized EPS |
|---|---|---|---|
| ADBE Q3 FY26 | 6.13 | 4.62 | 4.58 |
| DDOG Q2 2026 | 0.65 | 0.12 | 0.12 |
| BX Q3 2026 | 1.32 | 0.83 | 0.83 |
| GOOGL Q2 2026 | 9.11 | 9.11 | 2.62 |

Same-snapshot QQQ + SPY run (518 names, 2026-11-22): street − normalized on every name fired on 152 of 402 names with data (38%) and changed 4 verdicts, all false positives (APO, BX, CME, SNDK); the GAAP-basis rule fires on 10 of 115 (GOOGL, GEV, ECHO, CHTR, FITB, FRT, NTRS, TKO, MAA, SBAC) and changes none, since every fired name also fails another gate. Classes: 227 adjusted, 93 GAAP, 78 mixed, 95 unavailable. Among GAAP-basis names, |embedded| / FY0 has 9 names in 5–10% and 3 in 10–15%. The 10% line sits where the density thins (highest below 9.4%, lowest above 11.2%), not in a wide gap; revisit after three monthly runs (D13). CME is caught by the basis rule (street ≠ GAAP every quarter), not the normalized-income sanity, because Morningstar reports ~$1.4B of unusual items a quarter for it.

Scope limits: FY0 quarters are anchored on the newest annual statement column (≤ 15 months old), not Yahoo's `lastFiscalYearEnd` (stale for NVDA); US issuers with statement = estimate = price currency only, since an ADR's street EPS is per ADS and statement EPS per ordinary share; the unavailable note appears only for profitable names with a testable PEG. Normalized income is never derived from `Total Unusual Items` when the Morningstar row is NaN: on AMZN Q2 2026, the motivating quarter, those rows are NaN as well, so the derivation captures none of the disclosed $53.4B gain, and AMZN (GAAP basis) stays "unavailable (normalized income not reported)" with the #53 note. FMP is out of scope (noted "one-off check unavailable (not supported by FMP)"). Evidence: the #61 PR.

## D20 — WATCHLIST unlock from the traded price; labelled a valuation-pass price (2026-11-22)
The unlock was `market_cap / diluted shares x (ceiling / metric)`: a per-ordinary-share price in the statement currency, wrong for ADRs (BABA and BIDU are 8 ordinary shares per ADS, PDD 4, JD 2) and, after D18, in the wrong currency for converted caps. P/S and PEG both scale linearly with price, so the unlock is now `current_price x (ceiling / metric)`: exact on the traded scale with no share-count or FX assumption, and D18's suppression is lifted. `current_price` is the price the metrics were computed with: Yahoo `info.currentPrice`, then `regularMarketPrice` (the same quote behind forward P/E, D1, and market cap); the last adjusted history close only when both are missing (noted). FMP uses its quote price. No traded price → fall back to market cap / shares with a display note ("wrong for ADRs"), except for a converted cap, whose implied price is in the statement currency: no unlock, with a note. Advisory only: status, track and rank are unchanged, and the unlock stays WATCHLIST-only and is shed by RECENT_IPO. Display: the console, export header and README call it a "valuation-pass price: where P/S and PEG would pass at today's consensus estimates; recomputed each run; not a price target (D10)" and show the % move from today's price (`unlock_ps_pct`, `unlock_peg_pct`). Reasons for the label: consensus growth for high-growth names is systematically revised down (La Porta 1996; Bordalo et al. 2019), analysts revise sluggishly after bad news (Chan, Jegadeesh & Lakonishok 1996), and sell-side targets are met at 12 months only 38% of the time (Bradshaw, Brown & Huang 2013). Evidence: the #62 PR.

## D21 — Valuation thresholds kept: PEG <= 2, P/S <= 0.5 x growth (2026-11-22)
Both thresholds stay. **Provenance:** both arrived in the first screening commit (c9343c7, 2026-06-17) as "the validated spec", with no recorded source. PEG 2 matches Lynch's "very negative" band (PEG 0.5 very positive, 2 very negative), a fit found after the fact; no published source was found for 0.5 x growth. **PEG:** at a ceiling of 1.5 one passer moves to WATCHLIST (SHOP), at 1.0 three (SHOP, PLTR, NEM). The quality gates do the selecting, and the cap rejects only the clearly overpriced. A suspected bias, optimistic FY1 consensus for high-growth names (extrapolated from La Porta 1996 and Bordalo et al. 2019, whose findings concern long-term forecasts), is not fixed by a lower ceiling for everyone. It is unflagged on PASS names, since the D20 label is WATCHLIST-only (open). **P/S guardrail:** on the 2026-11-22 QQQ + SPY snapshot (493 screened), growth spikes inflate the ceiling (SNDK 189), but only one verdict turns on a spike (ANET, PASS -> WATCHLIST under any multi-year growth) and no rejection does: the other inflated names trade far below any ceiling. Multi-year growth also flips PLTR, an accelerating grower, and the median form leaves 16 names without a ceiling. One third and a cap at P/S 20 are unsourced recalibrations; a geometric form loosens (97 more names pass the P/S test). Consensus revenue growth is plausibly optimistic and slow to revise (extrapolated from EPS-forecast findings, Chan, Jegadeesh & Lakonishok 1996; not measured for revenue). A margin-aware P/S for Track B can't be judged: one QQQ + SPY name (GILD) reaches the test. **Root cause, left open:** growth is the newest quarter against its year-ago quarter for 462 of 493 names (Yahoo exposes ~5 quarters), and the Rule of 40 uses the same term. Latest-FY growth in both tests changes 5 verdicts (BKNG, AAPL, PAYX out of REJECTED; ANET, PLTR to WATCHLIST). The growth definition belongs to a follow-up issue that decides it for both tests at once. *Resolved by D22 (#67):* both tests use an estimated TTM growth; ANET and BKNG don't flip under it. Also open: whether P/S should apply to Track A names whose PEG passes (P/S is the only blocker for V, MA, VRSN, IBKR, BX). Revisit after three monthly runs (D13). Evidence: `docs/investigations/2026-11-valuation-thresholds.md`.

## D22 — One growth figure for the Rule of 40 and the P/S guardrail: true TTM, else the FY + quarter estimate (2026-11-23)
**Spec change; amends D21's open root cause.** Revenue growth feeds both the Rule of 40 and the P/S guardrail, in this order:

1. **A true TTM pair** whenever one exists: 8 quarters, FMP, the annual basis, or a latest fiscal year ending at the newest quarter, where the FY is the trailing year and the prior FY is the prior TTM. That exact path also needs the 5 newest quarterly revenue columns gap-free, because it divides their sum by the prior FY.
2. **Otherwise an estimated TTM growth:** the mean of latest-FY growth (two newest fiscal years, 350–380 days apart) and the latest-quarter YoY. It is used only when the FY ended at most 300 days before the newest quarter, and it is flagged `estimated TTM growth: blend of FY and latest quarter (FY ended …)`.
3. **Otherwise the annual basis**, or a precise skip when there is only one fiscal year or the two newest fiscal years aren't 350–380 days apart (a fiscal-year change would compare a stub period). The quarter YoY alone never decides growth.

Every input is a raw sourced line; nothing is extrapolated. Thresholds (40, 0.5, 2) are unchanged. The basis is recorded per name (`growth_basis`: TTM / annual / FY+quarter blend). The quarter YoY stays as an informational column (`growth_quarter_yoy`), with an advisory note when it sits more than 15 points below the growth used. Like every advisory layer, the note never changes `passed`, `track` or rank.

**Reason.** Scored against SEC companyfacts true-TTM growth (median abs error, points; names off by > 10):

| | First 24 names | Holdout 25 | All 49 |
|---|---|---|---|
| Quarter YoY (old rule) | 4.0 | 5.3 | 4.7; 12 |
| Mean of available YoY quarters | same as quarter YoY: ~5 Yahoo quarters give one pair | | |
| Latest FY | 4.2 | 3.7 | 3.9; 14 |
| 50/50 average | 2.0 | 2.9 | 2.3; 5 |
| Staleness-weighted blend ((4 − k)/4 FY + k/4 quarter) | 1.7 | 2.2 | 2.1; 7 |
| Chosen (50/50, exact pair at k = 0) | 2.0 | 2.4 | 2.3; 5 |

- **Why the 50/50 average.** It was found on the first sample and still won on a fresh holdout.
- **Why not the weighted blend.** It was adopted only if at least as good as the 50/50 average. It wins at the median but has more large misses (7 vs 5), a higher mean (6.6 vs 5.9) and is worse at k = 3, where most names sit in November.
- **Why not latest FY alone.** Its error grows with FY staleness, and it is much worse on acquisitive or spiking names (OMC, KDP, SNDK).
- **BKNG.** Yahoo's quarters equal its 10-Q facts ($8.893B vs $9.008B). The −1.3% quarter is real, not misaligned; its true TTM growth is +8.0%.
- **Revisit:** the staleness-weighted blend beat the 50/50 average at k = 1 (median 0.4 vs 2.7, n = 8) and lost at k = 3 (3.1 vs 2.6, n = 32). Re-score both at the next quarterly SEC comparison (D13), when more names sit at k = 0–1. Don't adopt a per-k rule on this sample alone.

**Same-snapshot diff** (2026-11-22, 518 names): 3 flips.
- AAPL REJECTED → WATCHLIST: exact TTM 15.1, Rule of 40 40.6; P/S and PEG still block.
- PAYX REJECTED → WATCHLIST: growth 11.4, Rule of 40 40.6; P/S and PEG block.
- PLTR PASS → WATCHLIST: growth 76.0, P/S 47.4 over a ceiling of 38.0.

On the 46 sampled TTM-basis names, the branch's verdict equals the verdict under SEC growth for all 46; the old rule matched 43.

**Caveats.** One snapshot and 49 names. Rerun in another quarter (D13). The Rule of 40 pairs the estimated growth with a true TTM margin, the same period mix the old quarter growth had. The cache schema moves to v9. TTM sums read a dated, gap-free window of quarters (D23, #71).

Evidence: `docs/investigations/2026-11-growth-definition.md`.

## D23 — TTM sums require a dated, gap-free window (2026-11-23)
**Bug fix (#71), not a spec change; amends how D22's TTM inputs are read.** Every TTM line (revenue, net income, OCF, capex, SBC, EBIT) and both diluted share counts are read at one window: the newest 4 quarter-end columns, anchored on the newest column with finite revenue. Adjacent ends must be 77–119 days apart, which admits 12- and 16-week quarters (COST, KR). Newest minus oldest must be 250–300 days (8-quarter window: 600–660). Cash-flow cells match the window dates within 10 days. The year-ago share count comes from the column 350–380 days back, not from the 5th finite cell.

- A gap in revenue, net income, OCF, capex or either share count → the whole company moves to the annual basis, with `quarterly <line> missing for <date>`. When the latest FY ends at the newest quarter, the annual basis is the exact trailing year.
- An SBC gap follows the #58 rule: annual basis when the annual statement reports SBC, else TTM with SBC assumed 0 (flagged). An EBIT gap stays advisory: ROIC is not computable, with the dated note, and the basis doesn't change.
- FMP sums by record position, so a gap in its 8 income or 4 cash-flow records raises `DataUnavailable` with the date.
- Nothing is summed across a gap, and nothing is filled. Thresholds are unchanged. The cache schema moves to v10. (Amended by D25: a gap is now filled from the quarter's filed SEC value when one passes the checks.)

**Reason.** `_row()` drops NaN cells, so "the newest 4" was the newest 4 *finite* cells: a missing quarter was replaced by the year-ago one. On 10 affected names, that sum missed SEC's true TTM revenue by −7.8% to +1.0% (median −2.5%). Each branch annual figure equals SEC's FY value exactly. On the 2026-11-22 QQQ + SPY snapshot, 53 names move from TTM to annual, and one verdict flips: APH PASS → REJECTED (net debt / FCF 3.1 on FY2025 FCF against post-acquisition debt; SEC's true TTM gives 2.68, so the stale fallback is wrong there). Most gaps sit in calendar 2026-06-30 (fiscal Q2), not fiscal Q4. #54's SEC data could later supply the missing quarter from 10-Q facts instead of the annual fallback.

Evidence: `docs/investigations/2026-11-ttm-gaps.md`.

## D24 — ROIC stays advisory in trend mode (2026-11-23)
**Kept, not a spec change (#45).** ROIC >= 10% gates Track A under `strict` only. In `trend` (the CLI default) it stays advisory, on both the current figure and the multi-year median. Definition unchanged: pre-tax operating income / (total debt + total equity - cash).

**Reason.** On the 2026-11-19 QQQ and SPY exports (and QQQ 2026-08-03, SPY 2026-07-11), no Track A PASS or WATCHLIST name has current ROIC below 10%. The profitable qualifiers that do (KDP, MRVL, SNPS, ALB, HPE, OMC, WAT) are already rejected by leverage, goodwill, earnings quality or consistency, so (a) gating current ROIC in trend flips nothing. (b) Gating the median flips SHOP, SNDK, RDDT (PASS) and PLTR (WATCHLIST) to REJECTED. Their ROIC is 23–160% now, and the low medians come from pre-profit, spin-off or trough years. Forgiving those years is the purpose of trend mode. RDDT has 2 usable years, so its median is thin evidence. The median stays visible (`roic_median`, `roic_durable`).

**Blind spots.** The ratio means nothing for financials (IBKR 3,333%, AMP 308%). Buybacks push equity low or negative (MA 106%; FTNT and VRSN not computable, never a fail). Expensed R&D understates invested capital in software.

**Revisit** when a trend-mode Track A PASS or WATCHLIST name shows current ROIC < 10% that no blind spot explains. Check this in the monthly runs (D13).

Evidence: `docs/investigations/2026-11-roic-trend.md`.

## D25 — A quarter missing from Yahoo's window is filled from SEC filings (2026-11-23)
**Data-sourcing change, not a spec change (#74); amends D23's "nothing is filled".** When D23 finds a cell missing in the TTM window, `YFinanceProvider` writes that quarter's filed value from SEC companyfacts (`etf_screen/sec.py`) into it before extraction. Basis selection, growth (D22) and every threshold are unchanged.

- **Which cells.** A cell is filled only if `_extract_yf` reads it:
  - revenue, net income, EBIT, OCF, capex and SBC at the 4 window dates;
  - revenue at the year-ago column too;
  - diluted shares at the newest and year-ago columns, only when a year-ago column exists and Yahoo's row is a diluted one.

  A row Yahoo never reports is left to the #58 rules.
- **Which values.** The fill takes us-gaap facts from 10-Q / 10-K (and their /A amendments) filed on or before the run date; the latest filing per period wins. The period end must match within ±10 days. A quarter is filled from:
  - a direct 3-month fact;
  - else YTD(n) − YTD(n−1), with FY − 9M YTD for a fiscal Q4. The subtracted YTD is the version filed by the minuend's filing, so a later recast can't mix bases.

  Diluted shares come only from a direct 3-month weighted average. A non-positive revenue, capex, SBC or share quarter is rejected.
- **Concept check.** Concepts are tried in a fixed order. One fills a line only if it agrees within 1% with every quarter Yahoo reports for that line (at least one), so a tag with another scope can't slip in.
- **No partial fills.** If any revenue, net income, share, OCF or capex gap stays unfilled, no fill is kept, because the name is annual either way. A name that ends up annual for another reason drops its "from SEC" notes.
- **Flags.** Each filled cell adds `Q <date> <line> from SEC <method>` to `low_confidence`.
- **Scope and failure.** Statements must be in USD. The fill needs `SEC_USER_AGENT` (the CLI reads the git-ignored project `.env`, never overriding the shell, never printing values). Each request has a 10 s whole-download timeout, at most 10 requests/s, inside the 60 s per-ticker deadline. A network failure stops SEC requests for the rest of the run. Any failure keeps D23's annual fallback with `SEC fill failed: <cause> (gaps at <dates>)`, never skips the name, and is not cached for the day. The cache schema moves to v11.

**Reason.** The 2026-06-30 vendor hole from #71 persists. On the 2026-11-23 QQQ + SPY snapshot (518 names), 63 names sit on the annual basis because of a dated gap. That fallback is an exact fiscal year but up to 9 months stale: median revenue error 4.8% against SEC's true TTM for the revenue-gap names, up to 30% (APH). With the fill:
- 25 of the 63 return to TTM through 67 filed cells;
- one verdict flips: APH REJECTED → PASS. Net debt / FCF moves from 3.13 to 2.67, and APH's revenue and FCF now equal SEC's true TTM exactly;
- no name changes Track A / B routing, and no net income changes sign.

The checks behind it:
- **Masking test:** 20 gap-free names, one known cell blanked each. 16 fill and match Yahoo's value exactly; 4 correctly stay unfilled.
- **Filing spot-check:** 22 filled cells in 5 names match the filings' own XBRL.

**Kept out.** Non-US filers. Missing income columns (D23's step check still fails). 52/53-week filers whose Yahoo labels drift more than 10 days (COST). Replacing Yahoo as the main source. Point-in-time history (#54, which reuses `sec.py`).

Evidence: `docs/investigations/2026-11-sec-fill.md`.

## D26 — A named universe is never a silently stale list (2026-11-23)
**Data-sourcing change, not a spec change (#8).** Gates, thresholds and routing are unchanged; only where the constituent list comes from, and how its age is judged.

- **QQQ, ARKK** read `holdings/<etf>-holdings.csv`. Age = the file's own as-of date, else its modification time; never today (also fixes `--holdings` files without a date column).
- **Missing, or older than `--max-holdings-age` (14 days)** → download, then validate:
  - the file parses;
  - the ticker count is in range: QQQ 90–110, ARKK 20–70;
  - the as-of date is within the max age.

  On success the file is written atomically, the old one is kept as `.bak`, and the run prints `refreshed from <url>, as-of <date>`. Any failure exits non-zero with manual download steps.
- **QQQ's source is the Nasdaq-100 index list** (`api.nasdaq.com/api/quote/list-type/nasdaq100`), labelled `Nasdaq-100 index constituents (Nasdaq API, as-of <data.date>)`, never "Invesco QQQ holdings". Invesco's download endpoint returns HTTP 406 to scripts, and QQQ fully replicates the index. The Nasdaq endpoint is unofficial, so a schema change is a loud failure, not a fallback.
- **SPY** stays a live Wikipedia fetch, labelled `Wikipedia (live fetch; page freshness not verified)`, with a 495–510 count check. A failure is an error. SSGA's official daily xlsx is a possible future source.
- **The bundled static list, or an old file, only with `--allow-stale`**, and then the Source line and export header say STALE.

**Reason.** The Wikipedia Nasdaq-100 page lost its constituents table (observed 2026-11-19). `--universe qqq` was therefore silently screening the July 2026 static list, with only a stderr warning. A screen run on a stale index can miss additions and keep removed names. An as-of of "today" on an undated file was a fabricated date.

**Kept out.** Other ETFs, HTML scraping, the SSGA xlsx.

## D27 — Yahoo revenue is cross-checked, fiscal years are matched, and an absent cash-flow row is derived (2026-12-28)
**Data-sourcing change, not a spec change (#84).** Gates, thresholds and routing are unchanged. In December 2026 Yahoo emptied its Total Revenue, EPS and average-share rows and moved them to new codes. yfinance reads those codes from 1.9.0, so that is now the minimum; an older version skips nearly every name with "no diluted share history".

The new codes are not always the old row. On 521 names, 2026-11-23 against 2026-12-28, 41 have a revenue period that differs by more than 1%, while Net Income, Operating Income and Operating Cash Flow, still served under their old names, match in every period. Three repairs run once, before the SEC fill (D25) and extraction, so every reader sees the same rows:

- **Revenue = Cost Of Revenue + Gross Profit when Total Revenue disagrees.** The sum equalled the old Total Revenue in 4,170 of 4,182 periods in November. A difference above 1% in any period, quarterly or annual, moves the whole name to the sum in both frames, and a period without both rows is then unknown. Two definitions in one name would create false growth. The sum also stands in for an absent Total Revenue row, before Operating Revenue. A name without both rows keeps Total Revenue and counts as not cross-checked.
  - Wrong quarters: HON 2025-12 6,860M → 22,739M, APTV 5,153M → 11,085M, IFF 2,589M → 5,052M, and SNA 2025-12 = its full year.
  - Changed definition: MO now includes excise taxes (FY2025 20.14B → 23.28B), which alone moved it from WATCHLIST to REJECTED.
- **The annual basis uses only fiscal years with both revenue and operating cash flow.** The new codes can publish a year before Yahoo's cash-flow rows do: KEYS, BDX, COO and DE were dividing FY2026 revenue into FY2025 cash flow. The multi-year history already aligned its own years. Another line missing in the newest matched year (capex for ABNB and COIN) still falls back to an older one (until D29).
- **An absent Operating Cash Flow row = Free Cash Flow − Capital Expenditure** (capex is negative), which matched in all but 12 of 4,371 periods. If either row is missing, nothing is derived. A row with a gap in one period is not absent.

Each repair adds a `low_confidence` note. `Company.revenue_check` (`ok`, `corrected`, `not checked`) feeds two data-health facts and never gates. The cache schema moves to v12.

**Rejected.** Subtracting excise taxes: it breaks BF-B and PM, whose Total Revenue did not change. "Cash Flow From Continuing Operating Activities" for a missing row: it differs from Operating Cash Flow in 220 of 4,574 periods across 62 names. Per-ticker rules.

**Effect.** 2026-11-23 snapshot: 0 status changes; TRI moves to the annual basis and ERIE to TTM, both still REJECTED. 2026-12-28 snapshot, against yfinance 1.9.0 without the repairs: ASML INSUFFICIENT_HISTORY → PASS, MO REJECTED → WATCHLIST, KEYS INSUFFICIENT_HISTORY → REJECTED.

## D28 — QQQ's list comes from Invesco first, the Nasdaq index list second (2026-12-28)
**Data-sourcing change, not a spec change (#89).** Replaces D26's choice of QQQ source; the rest of D26 stands, including the count and date checks and the loud failure.

- **First source: Invesco's holdings API** (`dng-api.invesco.com`, labelled `Invesco QQQ holdings`). It answers the project's own User-Agent. The as-of is its `effectiveBusinessDate`, because `effectiveDate` can be a market holiday. A payload without that date fails.
- **Rows are kept by security type** (common stock, ADR, New York registry share). The cash rows `USD` and `USDPDV` look like tickers. An unknown type fails the source, so a new type is never guessed in or out.
- **Second source: the Nasdaq index list**, unchanged and under its own label.
- **A source page saved by hand** as `holdings/qqq-holdings.csv` goes through the same checks and is converted.

**Reason.** On 2026-12-28 `api.nasdaq.com` accepted connections and then sent nothing, to `requests` and to curl, whatever the User-Agent. That points to bot filtering, so a longer timeout doesn't help. The 2026-12-24 Invesco list holds 101 names and matches the 2026-12-21 reconstitution.

**Rejected.** Disguising the client further to get past Nasdaq's block. Dating an undated list with today's date.

## D29 — Every annual figure comes from the matched fiscal years (2026-12-28)
**Data-sourcing change (#90).** Completes D27, which matched only revenue and operating cash flow. Gates and thresholds are unchanged. On the annual basis each other line was its newest non-empty value, so a line missing in the latest year silently came from an older one: ABNB used FY2022 capex with FY2025 revenue.

Capex, SBC, net income and operating income are now read at the newest matched year, and diluted shares at the two newest. When the line has no value there:

- **Capex, net income, diluted shares:** could not source, with the date (`annual capex unavailable from yfinance for 2025-12-31`). A NOT_APPLICABLE name keeps unknown capex (D2), so TFC and APO are not skipped. Data health counts these with its usual capex gap.
- **SBC:** the assumed zero is only for a company that doesn't report SBC. One that reported it recently has a gap, and zero is known to be wrong there, so the name could not be sourced (`recently reported SBC missing from yfinance for 2025-12-31`).
  - *Recently* means non-zero SBC in either of the two fiscal years before the matched year, or in any quarter Yahoo still shows. An older value alone doesn't count. On the TTM basis the matched year itself counts too, when it reports SBC but can't carry the name for another reason.
  - The rule covers the matched fiscal year, and a quarter of the TTM window with no usable annual basis.
  - Otherwise SBC stays zero, flagged. A NOT_APPLICABLE name is never skipped for this.
- **Operating income:** unknown, with a dated note. ROIC is advisory.

**A quarterly SBC gap moves a name to the annual basis (D18) only if the matched year reports SBC.** Otherwise the annual basis can't supply it either, so the name stays on TTM and the SBC rule above decides. The cache schema moves to v13.

**Data health** lists the SBC skips as a fact with every ticker, and warns only from 5 names: the few known ones would otherwise raise the same warning every month.

**Effect.** PASS and WATCHLIST do not change in either snapshot.

| Names | 2026-11-23 | 2026-12-28 | Cause |
|---|---|---|---|
| ABNB, COIN, FTV, LNT | REJECTED → could not source | same | no FY2025 capex |
| FFIV | no change (TTM) | REJECTED → could not source | no FY2026 diluted shares; dilution was read from FY2025 against FY2024 |
| FANG, RSG | REJECTED → could not source | same | SBC reported for FY2024, not since |
| MELI | INSUFFICIENT_HISTORY → could not source | same | SBC reported for FY2023, not since |
| CINF | annual → TTM, still NOT_APPLICABLE | same | its only SBC value is FY2021 |
| CMI | no change | annual → TTM, still REJECTED | its only SBC value is FY2021 |

**Rejected.** Using the newest year in which every line exists: it would screen COIN on FY2023. Filling the gap from SEC filings: out of scope for #90. Zero SBC for every name that lacks it: a company with high SBC and one blank year would pass the SBC gate. Skipping every name that lacks it: a company that never reports SBC is the case the sanctioned zero is for. An older year's SBC as a stand-in or an estimate: that is the bug this issue fixes.

## D30 — A stock that no longer trades is not screened, and a contradicted listing date is unknown (2026-12-29)
**Changes verdicts for delisted names (#91).** Gates, thresholds and the 12-month seasoning rule are unchanged. Both rules apply to the Yahoo provider only.

- **No recent trade → could not source.** The newest sign of trading is the later of the quote time (`regularMarketTime`) and the last price bar. When it is more than 10 days before the run, or neither exists, the name is skipped: `no recent price from yfinance (last 2026-12-04): may be delisted`. This covers every name, NOT_APPLICABLE ones included. Two sources, because either can be missing when one Yahoo request fails. Ten days covers long weekends and holidays.
- **A listing date more than 10 days from the first price bar, either way → unknown**, with a note. The name is then screened normally, as for any unknown date. The first bar is never used as the date. Without a price history nothing contradicts the date, so it is kept.

**Reason.** On 2026-12-28 AES and TECH became RECENT_IPO, listed 2026-07-17. Both had been delisted in early December (Form 25-NSE filed 2026-12-02). Yahoo keeps serving a delisted company's statements and last quote, with that false listing date and a single price bar; KVUE has the same date. Such a stock can't be bought and its price is frozen, so no verdict on it is useful. Treating only the date as unknown would have let a delisted name reach PASS.

**Effect.** 2026-11-23 snapshot: 0 changes. 2026-12-28 snapshot: AES and TECH, RECENT_IPO → could not source. Live on 2026-12-29: neither rule changes any of the 518 QQQ + SPY names, and all 518 have a first price bar on their listing date, including the recent listings (SPCX, MDLN) and spin-offs (HONA, Q, FDXF, VYLR). AES, TECH and KVUE, added as controls, are skipped. The cache schema moves to v14.

**Limits.** A trading halt longer than 10 days is skipped too. A complete `overrides.json` entry still rescues a skipped name, as for any other cause. The raw snapshots hold no price history, so `replay_diff` exercises the trading rule through the quote time only, and not the listing-date rule.

**Rejected.** SEC filing history: a private company can file for years before it lists (SPCX since 2002, RDDT since 2017), and SEC's ticker list drops delisted names. A price history longer than the listing date allows: a delisted name has one bar. The last split before the listing date: it misses KVUE, and the trading rule already covers AES and TECH. A note instead of a skip: the name could still be ranked.

## D31 — Fragility figures are informational, and only three of them raise a check (2026-12-29)
**Changes no verdict (#98).** `screen.fragility()` reads a finished result; `evaluate()` never calls it. The figures are exported for every screened name and reported for PASS and WATCHLIST. Turning any of them into a gate needs several monthly runs of evidence and its own decision.

Thresholds come from every screened name in the QQQ + SPY snapshots, not from the names that raised the question. "Raised" is the share of names where the figure is known.

| Figure | Check when | Raised 2026-11-23 | Raised 2026-12-28 | PASS / WATCHLIST names in December |
|---|---|---|---|---|
| Tax / pretax income | < 5% | 42 of 410 (10%) | 38 of 370 (10%) | RDDT 1.5%, PLTR 1.4% |
| Last-quarter SBC % minus TTM % | ≥ 1.0 point | 12 of 356 (3%) | 8 of 351 (2%) | RDDT, INTU |
| Receivables / quarterly revenue, change on the year | ≥ 10 points | 27 of 391 (7%) | 23 of 348 (7%) | none |
| PEG at the lowest FY1 estimate | never | fails for 149 of 222 (67%) | fails for 141 of 211 (67%) | 7 of 11 PASS names |
| PEG cushion | never | median 5.1% | median 5.4% | from 0.7% (MA) to 33.5% (STX) |

- **PEG at the lowest estimate raises nothing.** It fails for two in three names that pass PEG, so it doesn't separate them, and it rests on one analyst (RDDT's low is 51% below the average).
- **PEG cushion.** How far the average FY1 EPS can fall before PEG exceeds `PEG_MAX`, price and FY0 unchanged. With forward P/E f, growth g and M = `PEG_MAX`, the share left is k = (100M + sqrt((100M)² + 400M(1+g)f)) / (200M(1+g)), and the cushion is 1 − k. It has no threshold until there is history. A GAAP-unprofitable name has no cushion and no range: PEG never judges it, even when its adjusted consensus EPS is positive. For a CYCLICAL name it says nothing about the estimate itself.
- **Receivables are compared with a year ago and measured against revenue.** Quarter on quarter is mostly seasonal: AAPL is +40% against revenue +5%, but +10% against +12% on the year. A plain growth gap also flags tiny balances (VRSN +191%, at 2% of revenue). SNDK is up 8.0 points and not marked. At 7.5 points SNDK, ASML and FIX would be, all between 7.8 and 8.0, so they would come and go between runs; every report line shows the change instead.
- **Low tax has no exception for REITs** (11 of the 38 names). The note asks why the rate is low.
- **Unknown stays unknown.** A missing quarter gives no tax rate, not a 3-quarter one. An assumed-zero SBC has no quarter figure. A name on the annual basis has no last-quarter figures. With overridden PEG inputs there is no range, because the estimates and the P/E may describe different EPS. With an overridden TTM SBC or revenue there is no quarter comparison, because it would compare two sources.
- **EPS revisions** (30 and 90 days) are columns only: Yahoo gives no history to choose a threshold from. The raw snapshot stores the `eps_trend` table from 2026-12-29 on.
