"""Command-line entrypoint: ``python -m etf_screen.cli``.

Resolves a universe (or an explicit ticker list), fetches fundamentals through
the chosen provider (with optional manual overrides), runs the screen, and prints
a provenance header, Phase-1 elimination counts, a ranked survivor table,
per-name reasoning, an "SBC assumed 0" review section, and a "could not source"
section. Optionally exports the full result set to CSV/Markdown. Data is never
fabricated: unsourced names are reported, not guessed.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date
from math import isinf, isnan
from pathlib import Path

from tabulate import tabulate

from . import __version__, export as export_mod
from .health import compute_health
from .cache import DiskCache
from .constituents import (DEFAULT_MAX_AGE_DAYS, UNION_SEP, holdings_from_csv,
                           resolve_union, tickers_from_file)
from .overrides import apply_override, company_from_override, load_overrides
from .providers import DEFAULT_FETCH_TIMEOUT, PROVIDERS, DataProvider, DataUnavailable
from .screen import (
    CYCLICAL_GM_STDDEV_MIN, CYCLICAL_GM_YEARS, ONE_OFF_STRUCTURAL, PEG_MAX, UNLOCK_LABEL,
    UNLOCK_SUPPRESSED_NOTE, Result, ScreenStatus, annotate_sector_context, cyclical_note,
    evaluate, fragility, peg_untestable_reason, rank,
)


@dataclass
class Skipped:
    ticker: str
    reason: str


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m etf_screen.cli",
        description="Quality-growth screener for ETF constituents.",
    )
    p.add_argument("--provider", choices=sorted(PROVIDERS), default="yfinance",
                   help="data source (default: yfinance, no API key needed)")
    p.add_argument("--universe", default="qqq",
                   help="ETF(s) whose holdings to screen: qqq, spy, arkk, mid (alias "
                        "sp400), or a comma list such as qqq,spy for one de-duplicated "
                        "run (default: qqq)")
    p.add_argument("--max-holdings-age", type=int, default=DEFAULT_MAX_AGE_DAYS,
                   help="qqq/arkk: refresh holdings/<etf>-holdings.csv when older than "
                        f"N days (default: {DEFAULT_MAX_AGE_DAYS})")
    p.add_argument("--allow-stale", action="store_true",
                   help="accept a stale list (old holdings file or the bundled static "
                        "list) when no fresh one can be had; marked STALE")
    p.add_argument("--holdings", default=None,
                   help="path to an issuer holdings CSV (any ETF: ARK, iShares, "
                        "SSGA, ...); overrides --universe")
    p.add_argument("--tickers",
                   help="comma-separated tickers to screen instead of a universe")
    p.add_argument("--tickers-file", default=None,
                   help="path to a curated ticker-list file (one per line, # comments; "
                        "see universes/); same role as --tickers")
    p.add_argument("--limit", type=int, default=None,
                   help="screen at most N tickers (useful for cheap validation)")
    p.add_argument("--refresh", action="store_true",
                   help="ignore cached data and refetch")
    p.add_argument("--no-cache", action="store_true",
                   help="disable the per-day disk cache entirely")
    p.add_argument("--throttle", type=float, default=0.0,
                   help="seconds to sleep between fetches (rate-limit courtesy)")
    p.add_argument("--fetch-timeout", type=float, default=DEFAULT_FETCH_TIMEOUT,
                   help="wall-clock seconds allowed per uncached ticker fetch; a hung "
                        "call is reported under 'could not source' (default: "
                        f"{DEFAULT_FETCH_TIMEOUT:g}; 0 disables)")
    p.add_argument("--overrides", default="overrides.json",
                   help="path to a git-ignored overrides.json (default: overrides.json)")
    p.add_argument("--export", choices=("csv", "md"), default=None,
                   help="also write the full result set to a file")
    p.add_argument("--out", default=None,
                   help="export path (default: results/etf_screen_<universe>_<date>.<ext>)")
    p.add_argument("--sector-context", action="store_true",
                   help="show the verbose sector-context view (informational; the "
                        "Sector column and export fields are always present)")
    p.add_argument("--rank", choices=("rule40", "sector-relative"), default="rule40",
                   help="survivor ordering: absolute Rule of 40 (default) or "
                        "within-sector attractiveness (informational re-sort only)")
    p.add_argument("--consistency-years", type=int, default=3,
                   help="multi-year consistency gate window (default: 3); 0 bypasses "
                        "the gate entirely for a snapshot-only baseline run")
    p.add_argument("--consistency-mode", choices=("strict", "trend"), default="trend",
                   help="Track-A durability rule: 'trend' (default, trajectory-aware "
                        "— recency anchor + average + no lumpy collapse) or 'strict' "
                        "(Rule of 40 in every year). Track B is unaffected.")
    p.add_argument("--ipo-seasoning-months", type=int, default=12,
                   help="names listed within the last N months are set aside as "
                        "RECENT_IPO, never in the shortlist (default: 12; 0 disables)")
    return p


def _resolve_universe(args):
    """Return (tickers, source, as_of, is_stale, names, label, membership).

    Precedence: explicit ``--tickers`` > a ``--tickers-file`` list > a
    ``--holdings`` CSV > a named ``--universe`` (a comma list is one
    de-duplicated union, #47). ``membership`` maps each ticker to the
    universes it belongs to.
    """
    if args.tickers:
        tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        return (tickers, "explicit --tickers", date.today().isoformat(), False, {},
                "tickers", _tagged(tickers, "tickers"))
    if args.tickers_file:
        path = Path(args.tickers_file)
        tickers = tickers_from_file(path)
        return (tickers, f"tickers file: {path.name}", date.today().isoformat(),
                False, {}, path.stem, _tagged(tickers, path.stem))
    if args.holdings:
        h = holdings_from_csv(args.holdings)
        label = h.etf.lower()
        return (h.tickers, h.source, h.as_of, h.is_stale, h.names, label,
                _tagged(h.tickers, label))
    h = resolve_union(args.universe.split(","), max_age_days=args.max_holdings_age,
                      allow_stale=args.allow_stale)
    label = h.etf.lower()
    return h.tickers, h.source, h.as_of, h.is_stale, h.names, label, h.membership


def _tagged(tickers: list[str], label: str) -> dict[str, list[str]]:
    return {t: [label] for t in tickers}


def _make_provider(args) -> DataProvider:
    """Build the chosen provider, exiting cleanly if it can't be constructed."""
    cache = None if args.no_cache else DiskCache(
        args.provider, enabled=True, refresh=args.refresh)
    try:
        return PROVIDERS[args.provider](cache=cache, fetch_timeout=args.fetch_timeout)
    except DataUnavailable as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)


def _screen_one(provider, ticker, override, consistency_years=0,
                consistency_mode="trend", ipo_seasoning_months=12) -> Result | Skipped:
    """Fetch + (optionally override) + evaluate one ticker, or report it skipped."""
    try:
        company = provider.fetch(ticker)
        if override:
            company = apply_override(company, override)
        return evaluate(company, consistency_years=consistency_years,
                        consistency_mode=consistency_mode,
                        ipo_seasoning_months=ipo_seasoning_months)
    except DataUnavailable as exc:
        if override:  # provider had nothing, but the user supplied verified data
            rescued = company_from_override(ticker, override)
            if rescued is not None:
                # An override-rescued name carries no annual history, so the gate
                # will route it to INSUFFICIENT_HISTORY when enabled.
                return evaluate(rescued, consistency_years=consistency_years,
                                consistency_mode=consistency_mode,
                                ipo_seasoning_months=ipo_seasoning_months)
        return Skipped(ticker, str(exc))
    except Exception as exc:  # unexpected provider/parse error -> report, skip
        return Skipped(ticker, f"unexpected error: {exc}")


def run(args) -> int:
    try:
        (tickers, source, as_of, stale, names, label,
         membership) = _resolve_universe(args)
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.limit is not None:
        tickers = tickers[: args.limit]
    provider = _make_provider(args)
    overrides = load_overrides(args.overrides)

    results: list[Result] = []
    skipped: list[Skipped] = []
    for i, ticker in enumerate(tickers):
        outcome = _screen_one(provider, ticker, overrides.get(ticker),
                              consistency_years=args.consistency_years,
                              consistency_mode=args.consistency_mode,
                              ipo_seasoning_months=args.ipo_seasoning_months)
        (skipped if isinstance(outcome, Skipped) else results).append(outcome)
        if args.throttle and i < len(tickers) - 1:
            time.sleep(args.throttle)

    # Informational only — attaches sector context; never alters any verdict.
    sector_stats = annotate_sector_context(results)

    # Informational only (#13): one block, printed and written to the export header.
    health = compute_health(results, skipped, source=source, as_of=as_of, stale=stale,
                            run_date=date.today().isoformat(),
                            provider=args.provider).lines()

    _report(args, source, as_of, stale, tickers, results, skipped, names,
            sector_stats, label, membership=membership, health=health)

    if args.export:
        _do_export(args, source, as_of, stale, results, skipped, names, label,
                   membership, health)
    return 0


def _do_export(args, source, as_of, stale, results, skipped, names, label,
               membership=None, health=()) -> None:
    universe = label
    run_date = date.today().isoformat()
    if args.out:
        path = Path(args.out)
    else:
        # Default export lands in results/ (git-ignored, regenerable snapshots);
        # committed curated snapshots live only in examples/.
        path = export_mod.DEFAULT_EXPORT_DIR / export_mod.default_filename(
            universe, run_date, args.export)
        path.parent.mkdir(parents=True, exist_ok=True)
    prov = export_mod.Provenance(args.provider, universe, source, as_of, run_date,
                                 stale=stale, health=list(health),
                                 context=[ln for ln in (concentration_line(results),
                                                        cyclical_line(results)) if ln])
    rows = export_mod.build_rows(results, skipped, names, membership)
    export_mod.export(path, args.export, prov, rows)
    print(f"\nExported {len(rows)} rows to {path}")


def _report(args, source, as_of, stale, tickers, results, skipped, names,
            sector_stats, label, membership=None, health=()) -> None:
    survivors = rank(results, mode=args.rank)
    membership = membership or {}
    parts = sorted({u for tags in membership.values() for u in tags})
    multi = len(parts) > 1
    # PRE_REVENUE, NOT_APPLICABLE, INSUFFICIENT_HISTORY and RECENT_IPO names each get their own
    # section; keep them out of the ordinary rejection list (a failed-gate name
    # stays a normal reject).
    pre_revenue = [r for r in results if r.status is ScreenStatus.PRE_REVENUE]
    not_applicable = [r for r in results if r.not_applicable]
    insufficient = [r for r in results if r.insufficient_history]
    recent_ipos = [r for r in results if r.recent_ipo]
    watchlist = [r for r in results if r.watchlist]
    needs_data = [r for r in results if r.needs_data]
    rejected = [r for r in results if r.status is ScreenStatus.REJECTED
                or r.status is ScreenStatus.NOT_EVALUABLE]
    # Assumed-zero lines matter only where a gate read them.
    screened = [r for r in results if not r.not_applicable]
    sbc_assumed = [r for r in screened if r.sbc_assumed_zero]
    bs_assumed = [r for r in screened
                  if r.company.goodwill_assumed_zero or r.company.debt_assumed_zero]
    gated_out = sum(1 for r in rejected
                    if any("consistency gate" in reason for reason in r.reasons))

    # --- provenance header ---
    print("=" * 78)
    print(f"etf-quality-screen v{__version__}  |  run {date.today().isoformat()}")
    print(f"Provider : {args.provider}")
    if multi:
        overlap = sum(1 for tags in membership.values() if len(tags) > 1)
        listed_total = sum(len(tags) for tags in membership.values())
        print(f"Universe : {label} ({len(tickers)} of {len(membership)} unique tickers; "
              f"{listed_total} listed, {overlap} in more than one)")
        print(f"Source   :{'  [STALE]' if stale else ''}")
        for part in source.split(UNION_SEP):
            print(f"  {part}")
    else:
        print(f"Universe : {'explicit' if args.tickers else label} "
              f"({len(tickers)} tickers)")
        print(f"Source   : {source}{'  [STALE]' if stale else ''}")
    print(f"As-of    : {as_of}")
    print("=" * 78)

    # --- data health (informational; warnings never gate a verdict) ---
    print("\nData health")
    for line in health:
        print(f"  {line}")

    # --- Phase-1 elimination counts ---
    print("\nPhase-1 elimination counts")
    print(f"  screened        : {len(tickers)}")
    print(f"  evaluated       : {len(screened)}")
    if not_applicable:
        print(f"  not applicable  : {len(not_applicable)} (balance-sheet financials — "
              f"see section)")
    print(f"  could not source: {len(skipped)}")
    print(f"  passed          : {len(survivors)}")
    print(f"  watchlist       : {len(watchlist)} (quality passed, valuation failed)")
    if needs_data:
        print(f"  needs data      : {len(needs_data)} (PEG untestable — see section)")
    print(f"  rejected        : {len(rejected)}")
    if pre_revenue:
        print(f"  pre-revenue     : {len(pre_revenue)} (firewall — no metric math)")
    if recent_ipos:
        print(f"  recent IPOs     : {len(recent_ipos)} "
              f"(< {args.ipo_seasoning_months} mo seasoning — set aside)")
    print("  rejected by balance-sheet gate (names may fail more than one):")
    print(f"    Leverage >3x  : {sum(1 for r in rejected if not r.pass_leverage)}")
    print(f"    Goodwill >40% : {sum(1 for r in rejected if not r.pass_goodwill)}")
    print(f"    ROIC <10%     : {sum(1 for r in rejected if r.roic_applied and not r.pass_roic)}")
    eq_fails = sum(1 for r in rejected
                   if r.earnings_quality_applicable and not r.pass_earnings_quality)
    print(f"    Earnings qlty : {eq_fails}")
    if args.consistency_years:
        print(f"  consistency gate: {gated_out} demoted, "
              f"{len(insufficient)} insufficient history "
              f"({args.consistency_years}-yr window)")
    print(f"  SBC assumed 0   : {len(sbc_assumed)} (review below)")
    print("  rejected by filter (names may fail more than one):")
    print(f"    Rule of 40    : {sum(1 for r in rejected if not r.pass_rule40)}")
    print(f"    P/S guardrail : {sum(1 for r in rejected if not r.pass_ps)}")
    print(f"    SBC > 15%     : {sum(1 for r in rejected if not r.pass_sbc)}")
    # PEG administered and failed: ratio > 2, or consensus EPS growth <= 0 (peg None).
    peg_failed = sum(1 for r in rejected if not r.pass_peg
                     and r.company.net_income_ttm > 0
                     and r.company.forward_pe is not None
                     and r.company.forward_eps_growth is not None)
    print(f"    PEG (Track A) : {peg_failed}")

    # --- ranked survivor table ---
    rank_label = ("Rule of 40" if args.rank == "rule40"
                  else "within-sector attractiveness")
    print(f"\nShortlist ({len(survivors)} names) — ranked by {rank_label}\n")
    if survivors:
        rows = [[
            i + 1, r.ticker, _short(r.name), _short(r.sector, 20), r.track,
            _f(r.growth), _f(r.adj_margin), _f(r.rule40), _f(r.p_s, 1),
            _f(r.dilution), _f(r.sbc_pct), _peg(r.peg),
            _f(r.net_debt_to_fcf, 1), _pct(r.goodwill_to_assets, 0), _pct(r.roic),
            _roic_hist(r), _eq_ratio(r), _gm(r),
            _f(r.pct_off_ath), _f(r.three_month_return),
            export_mod.rule40_hist(r),
        ] + ([_univ(r, membership)] if multi else []) for i, r in enumerate(survivors)]
        headers = ["#", "Ticker", "Company", "Sector", "Track", "Growth%",
                   "AdjFCF%", "Rule40", "P/S", "Dil%", "SBC%", "PEG",
                   "NetDebt/FCF", "GW/Assets%", "ROIC%", "ROIC Med(y)", "EQ(y)",
                   "GM% (σ,y)", "ATH%", "3M%", "Rule40 Hist"] + (["Univ"] if multi else [])
        print(tabulate(rows, headers=headers, floatfmt=".1f"))
    else:
        print("  (empty — a strict screen producing no survivors is a valid result)")

    concentration = concentration_line(results)
    if concentration:
        print(f"\n{concentration}")

    # --- sector context (informational; gated behind --sector-context) ---
    if args.sector_context:
        _report_sector_context(survivors, results, sector_stats)

    # --- per-name reasoning ---
    if survivors:
        print("\nWhy survivors passed:")
        for r in survivors:
            print(f"  {r.ticker} ({_short(r.name)}): {r.track} "
                  f"(Rule40 {_f(r.rule40)}, P/S {_f(r.p_s, 1)} vs guardrail "
                  f"{_f(r.ps_guardrail, 1)}, SBC {_f(r.sbc_pct)}%"
                  f"{', PEG ' + _peg(r.peg) if r.peg else ''}){_flags(r)}")

    # --- cyclical flag (informational, D3): never a gate, never reorders the table ---
    flagged = _cyclical_names(results)
    if flagged:
        print(f"\nCYCLICAL ({len(flagged)}) — informational, never changes a verdict: gross "
              f"margin swung by {CYCLICAL_GM_STDDEV_MIN:.0f}+ points (stddev over the newest "
              f"{CYCLICAL_GM_YEARS} fiscal years). Not flagged doesn't mean not cyclical: "
              f"LRCX, ASML and KLAC are cyclical with stable margins:")
        for r in flagged:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}, "
                  f"{r.status.name}: {cyclical_note(r.margin_profile)}")

    # --- fragility (informational, D31): never a gate, never reorders the table ---
    leaning = survivors + watchlist
    if leaning:
        print(f"\nFragility ({len(leaning)}) — informational, never changes a verdict: how "
              f"far the numbers behind it can move. PEG cushion = how much the average FY1 "
              f"EPS estimate can fall before PEG exceeds {PEG_MAX:.0f}. Failing PEG at the "
              f"lowest estimate is normal (about two in three names that pass):")
        for r in leaning:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}, "
                  f"{r.status.name}: {fragility_line(r)}")

    # --- watchlist: quality passed, valuation failed — valuation-pass prices ---
    if watchlist:
        print(f"\nWATCHLIST ({len(watchlist)}) — wonderful business, wrong price; "
              f"{UNLOCK_LABEL}; % = move from today's price:")
        for r in watchlist:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"{'; '.join(r.reasons)} -> {_unlocks(r)}{_flags(r)}")

    # --- needs data: every testable gate passed, PEG had no estimates to test ---
    if needs_data:
        print(f"\nNEEDS_DATA ({len(needs_data)}) — every testable gate passed but PEG "
              f"could not be tested (consensus estimates missing, non-positive or "
              f"in another currency, common for unsponsored ADRs; or consensus FY0 "
              f"distorted by one-off items). Not in the "
              f"shortlist; verify estimates yourself and supply forward_pe "
              f"(= price / FY1 consensus EPS) and forward_eps_growth "
              f"(= 100 x (FY1 / FY0 - 1)) in overrides.json to complete the screen "
              f"(also a verified market_cap when the Yahoo cap looks wrong — an "
              f"uncorrected OTC/ADR cap would finish the screen against a fictional "
              f"valuation):")
        for r in needs_data:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"Rule40 {_f(r.rule40)}, "
                  f"P/S {_f(r.p_s, 1)} vs guardrail {_f(r.ps_guardrail, 1)}, "
                  f"SBC {_f(r.sbc_pct)}%; {peg_untestable_reason(r.company)}"
                  f"{_flags(r)}")
            if r.one_off_task is not None:
                _print_one_off_task(r.one_off_task)

    line = one_off_not_run_line(screened)
    if line:
        print(f"\n{line}")

    if rejected:
        print("\nWhy names were rejected:")
        for r in rejected:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"{'; '.join(r.reasons)}{_flags(r)}")

    # --- SBC assumed 0 review section ---
    if sbc_assumed:
        print(f"\nSBC assumed 0 ({len(sbc_assumed)}) — source reported no SBC line; "
              f"VERIFY these before trusting their verdict:")
        for r in sbc_assumed:
            verdict = r.track if r.passed else "rejected"
            print(f"  {r.ticker} ({_short(r.name)}): {verdict} "
                  f"(Rule40 {_f(r.rule40)}, SBC% shown as {_f(r.sbc_pct)})")

    # --- balance-sheet assumed-0 review section ---
    if bs_assumed:
        print(f"\nBalance-sheet line assumed 0 ({len(bs_assumed)}) — source reported no "
              f"goodwill/total-debt line; VERIFY before trusting the leverage/goodwill gates:")
        for r in bs_assumed:
            lines = []
            if r.company.goodwill_assumed_zero:
                lines.append("goodwill")
            if r.company.debt_assumed_zero:
                lines.append("total debt")
            verdict = r.track if r.passed else "rejected"
            print(f"  {r.ticker} ({_short(r.name)}): {verdict} "
                  f"(assumed 0: {', '.join(lines)})")

    # --- pre-revenue firewall ---
    if pre_revenue:
        print(f"\nPRE_REVENUE ({len(pre_revenue)}) — no trailing revenue; the firewall "
              f"fired before any metric math:")
        for r in pre_revenue:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}")

    # --- balance-sheet financials (D2): set aside before any metric math ---
    if not_applicable:
        print(f"\nNOT_APPLICABLE ({len(not_applicable)}) — balance-sheet financials: loan, "
              f"deposit, float or client flows run through operating cash flow, so FCF "
              f"margin and the Rule of 40 are not meaningful. Not a rejection; judge "
              f"them with bank or insurer measures:")
        for r in not_applicable:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"{'; '.join(r.reasons)}")

    # --- recent IPOs (unseasoned listings — set aside, never in the shortlist) ---
    if recent_ipos:
        print(f"\nRECENT_IPO ({len(recent_ipos)}) — listed within the last "
              f"{args.ipo_seasoning_months} months; history-based gates have no "
              f"history and IPO-year base rates are hostile. Revisit once seasoned:")
        for r in recent_ipos:
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"listed {r.company.ipo_date}{_applicability(r)}")

    # --- insufficient history (cleared the snapshot, lacked annual history) ---
    if insufficient:
        print(f"\nINSUFFICIENT_HISTORY ({len(insufficient)}) — cleared the snapshot "
              f"but lacked a long enough annual record for the consistency gate:")
        for r in insufficient:
            c = r.consistency
            print(f"  {r.ticker} ({_short(r.name)}){_univ_tag(r, membership, multi)}: "
                  f"{c.years_available} of {c.years_required} yrs available"
                  f"{_applicability(r)}")

    # --- could not source ---
    if skipped:
        print(f"\nCould not source ({len(skipped)}) — skipped, never fabricated:")
        for s in skipped:
            print(f"  {s.ticker} ({_short(names.get(s.ticker, s.ticker))})"
                  f"{_univ_tag(s, membership, multi)}: {s.reason}")


def _univ(r, membership: dict[str, list[str]]) -> str:
    return ";".join(membership.get(r.ticker, []))


def _univ_tag(r, membership: dict[str, list[str]], multi: bool) -> str:
    return f" [{_univ(r, membership)}]" if multi else ""


def _report_sector_context(survivors, results, sector_stats) -> None:
    """Print the like-with-like sector view: survivors vs. their sector medians,
    plus a per-sector summary. Purely informational — never a gate."""
    print("\nSector context (informational — compares like-with-like; never gates "
          "a verdict)")

    if survivors:
        print("\n  Survivors vs. their sector median:")
        for r in survivors:
            ctx = r.sector_context
            if ctx and ctx.available:
                print(f"    {r.ticker} ({_short(r.sector, 22)}): "
                      f"{_vs(r.p_s, ctx, 'p_s', 'P/S', 1)}, "
                      f"{_vs(r.peg, ctx, 'peg', 'PEG', 2)}, "
                      f"{_vs(r.rule40, ctx, 'rule40', 'Rule40', 1)}")
            else:
                note = ctx.note if ctx else "n/a"
                print(f"    {r.ticker} ({_short(r.sector, 22)}): {note}")

    # Per-sector summary block (#names, median Rule40 / P/S / PEG).
    if sector_stats:
        print("\n  Per-sector medians (sectors with >= 5 evaluable peers):")
        rows = []
        for sec in sorted(sector_stats):
            st = sector_stats[sec]
            rows.append([_short(sec, 26), st.n, _med(st, "rule40"),
                         _med(st, "p_s", 1), _med(st, "peg", 2)])
        print(tabulate(rows, headers=["Sector", "#", "Rule40", "P/S", "PEG"],
                       floatfmt=".1f", tablefmt="simple"))
    else:
        print("\n  Per-sector medians: none — no sector reached 5 evaluable peers.")

    # Note sparse coverage (expected for small universes like ARKK).
    sparse = sorted({r.sector for r in results
                     if r.sector_context and not r.sector_context.available
                     and r.sector != "Unknown"})
    if sparse:
        print(f"\n  Note: {len(sparse)} sector(s) had too few peers (<5) for a "
              f"median — expected for small universes: {', '.join(sparse)}.")


def _vs(value, ctx, metric, label, nd: int = 1) -> str:
    """Render `Label V (sector med M)` for one metric against its sector median."""
    med = ctx.medians.get(metric)
    val = _peg(value) if metric == "peg" else _f(value, nd)
    med_s = _peg(med) if metric == "peg" else _f(med, nd)
    return f"{label} {val} (sector med {med_s})"


def _med(st, metric: str, nd: int = 1) -> str:
    med = st.medians.get(metric)
    return "N/A" if med is None else f"{med:.{nd}f}"


# --- small formatting helpers ---
def _f(x: float, nd: int = 1) -> str:
    return "N/A" if x is None or isnan(x) else f"{x:.{nd}f}"


def _peg(peg) -> str:
    return "N/A" if peg is None else f"{peg:.2f}"


def _pct(x, nd: int = 1) -> str:
    """Render a ratio as a percentage; None or NaN -> N/A (e.g. ROIC, goodwill/assets)."""
    return "N/A" if x is None or isnan(x) else f"{x * 100:.{nd}f}"


def _roic_hist(r: Result) -> str:
    """Render the multi-year ROIC-history annotation, e.g. '18.2 (7y)'."""
    rh = r.roic_history
    if rh is None or rh.median is None:
        return "N/A"
    return f"{rh.median * 100:.1f} ({rh.years_used}y)"


def _eq_ratio(r: Result) -> str:
    """Render the earnings-quality ratio, e.g. '1.25 (3y)'; N/A when not applicable."""
    if not r.earnings_quality_applicable or r.earnings_quality_ratio is None:
        return "N/A"
    return f"{r.earnings_quality_ratio:.2f} ({r.earnings_quality_years}y)"


def _unlocks(r: Result) -> str:
    """Render a watchlist name's valuation-pass price(s) with the % move from today's
    price, e.g. 'valuation-pass price: P/S $172.10 (-31%), PEG $186.40 (-25%)'."""
    parts = []
    if r.unlock_ps_price is not None:
        parts.append(f"P/S ${r.unlock_ps_price:,.2f} ({r.unlock_ps_pct:+.0f}%)")
    if r.unlock_peg_price is not None:
        parts.append(f"PEG ${r.unlock_peg_price:,.2f} ({r.unlock_peg_pct:+.0f}%)")
    if not parts:
        if UNLOCK_SUPPRESSED_NOTE in r.low_confidence_notes:
            return "valuation-pass price N/A (converted market cap, no traded price)"
        return "valuation-pass price N/A (growth <= 0 — must re-qualify on quality, not price)"
    return "valuation-pass price: " + ", ".join(parts)


def _gm(r: Result) -> str:
    """Render the gross-margin annotation, e.g. '75.0 (σ0.1, 6y)'; N/A when not applicable."""
    mp = r.margin_profile
    if mp is None or mp.not_applicable or mp.gm_latest is None:
        return "N/A"
    return f"{mp.gm_latest:.1f} (σ{mp.gm_stddev:.1f}, {mp.years_used}y)"


def _short(s: str, n: int = 24) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _cyclical_names(results: list[Result]) -> list[Result]:
    """Flagged PASS, then WATCHLIST, then NEEDS_DATA names (D3)."""
    return [r for status in (ScreenStatus.PASS, ScreenStatus.WATCHLIST, ScreenStatus.NEEDS_DATA)
            for r in results
            if r.status is status and r.margin_profile and r.margin_profile.cyclical]


def cyclical_line(results: list[Result]) -> str | None:
    """The export-header line naming the flagged names, or None."""
    names = ", ".join(f"{r.ticker} ({r.status.name})" for r in _cyclical_names(results))
    return f"cyclical flag: {names}" if names else None


def fragility_line(r: Result) -> str:
    """One name's fragility figures (#98): the PEG cushion first, raised checks last."""
    f = fragility(r)

    def peg(x):
        return "N/A" if x is None else "EPS falls" if isinf(x) else f"{x:.2f}"

    parts = [f"PEG cushion {f.cushion_cause}" if f.peg_cushion_pct is None
             else f"PEG cushion {f.peg_cushion_pct:.1f}%"]
    if f.peg_low is None and f.peg_high is None:
        parts.append(f"PEG at low / average / high {f.range_cause}")
    else:
        n = r.company.fy1_analysts
        parts.append(f"PEG at low / average / high {peg(f.peg_low)} / {peg(r.peg)} / "
                     f"{peg(f.peg_high)}" + (f" ({n} analysts)" if n is not None else ""))
    parts.append(f"tax {f.tax_cause}" if f.tax_rate_pct is None
                 else f"tax {f.tax_rate_pct:.1f}%")
    parts.append(f"last-quarter SBC {f.sbc_cause}" if f.sbc_latest_q_pct is None
                 else f"SBC {f.sbc_latest_q_pct:.1f}% last quarter vs {r.sbc_pct:.1f}% TTM")
    parts.append(f"receivables {f.receivables_cause}" if f.receivables_chg_pts is None
                 else f"receivables {f.receivables_chg_pts:+.1f} points of quarterly "
                      f"revenue on the year")
    return "; ".join(parts) + (f"  [check: {', '.join(f.checks)}]" if f.checks else "")


def concentration_line(results: list[Result]) -> str | None:
    """How many PASS names share a sector or industry label; None when none do (#15).

    Labels only: a theme that spans industries is never inferred. Names the largest
    sector (every one on a tie) and each industry with two or more names.
    """
    passed = [r for r in results if r.passed]
    sectors = Counter(r.sector for r in passed if r.sector not in ("", "Unknown"))
    industries: dict[str, list[str]] = {}
    for r in passed:
        if r.company.industry not in ("", "Unknown", None):
            industries.setdefault(r.company.industry, []).append(r.ticker)
    parts = []
    top = max(sectors.values(), default=0)
    if top >= 2:
        parts.append(", ".join(f"{s} {n} of {len(passed)}"
                               for s, n in sorted(sectors.items()) if n == top))
    shared = sorted(((i, sorted(t)) for i, t in industries.items() if len(t) >= 2),
                    key=lambda it: (-len(it[1]), it[0]))
    if shared:
        parts.append("shared industries: " + ", ".join(
            f"{i} {len(t)} ({', '.join(t)})" for i, t in shared))
    return f"concentration (PASS names): {'; '.join(parts)}" if parts else None


def one_off_not_run_line(results: list[Result]) -> str | None:
    """One summary line for the structural reasons the #61 check did not run (D19)."""
    kinds = Counter(ONE_OFF_STRUCTURAL[c] for r in results
                    if (c := r.one_off_unavailable_cause) in ONE_OFF_STRUCTURAL)
    if not kinds:
        return None
    parts = ", ".join(f"{k} {kinds[k]}" for k in ("mixed basis", "non-US", "FMP"))
    return (f"one-off check not run for {sum(kinds.values())} names ({parts}): "
            f"see export")


def _print_one_off_task(o) -> None:
    """The #61 verification task under a NEEDS_DATA line (guidance, never applied)."""
    print(f"      verify: {o.verify}")
    if o.growth_adj is None:
        print(f"      not worth checking: FY0 minus the one-offs is {o.eps_fy0_adj:.2f} "
              f"(<= 0), so PEG stays undefined even if confirmed")
    elif o.peg_if_confirmed is None:
        print(f"      not worth checking: adjusted growth {o.growth_adj:.1f}% (<= 0) "
              f"would still fail PEG")
    elif not o.would_pass:
        print(f"      not worth checking: PEG {o.peg_if_confirmed:.2f} even if confirmed "
              f"(> {PEG_MAX:.0f})")
    else:
        print(f"      if confirmed: FY0 {o.eps_fy0_adj:.2f}, growth {o.growth_adj:.1f}%, "
              f"PEG {o.peg_if_confirmed:.2f} (passes <= {PEG_MAX:.0f}); "
              f"overrides.json: {o.override_json}")


def _applicability(r: Result) -> str:
    """The "applicability not checked" note for sections that print no other flags (#9)."""
    return f"  [{r.applicability_note}]" if r.applicability_note else ""


def _flags(r: Result) -> str:
    """Render basis / override / low-confidence / advisory annotations for a result line."""
    tags = []
    if r.manual_override:
        tags.append("manual override: " + ", ".join(r.company.overridden_fields))
    if r.basis and r.basis != "TTM":
        tags.append(f"basis: {r.basis}")
    if r.low_confidence_notes:
        tags.append("low-confidence: " + ", ".join(r.low_confidence_notes))
    if r.otc_adr_data_suspect:
        tags.append("otc_adr_data_suspect: Yahoo OTC ADR caps/statements often broken")
    if r.financial_sector_note:
        tags.append(r.financial_sector_note)
    if r.roic_history and r.roic_history.durable:
        tags.append("roic_durable")
    if r.margin_profile and r.margin_profile.pricing_power:
        tags.append("pricing_power")
    if r.margin_profile and r.margin_profile.not_applicable:
        tags.append("gm_not_applicable")
    if r.margin_profile and r.margin_profile.cyclical:
        tags.append("CYCLICAL")
    if r.hot:
        tags.append("HOT: parabolic near ATH — patience case, not a rejection")
    return f"  [{' | '.join(tags)}]" if tags else ""


#: The project-root ``.env`` (git-ignored): SEC_USER_AGENT, FMP_API_KEY.
DOTENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _load_dotenv(path: Path = DOTENV_PATH) -> None:
    """Set ``KEY=value`` lines from ``path`` into the environment (#74).

    Minimal and stdlib-only: ``#`` comments, blank lines and an ``export`` prefix are
    skipped, and matching outer quotes are stripped. A variable already set is never
    overridden. Values are never printed or logged; a missing or unreadable file is
    silently ignored.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    args = build_parser().parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
