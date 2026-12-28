"""Run-level data-health summary (#13): pure, informational, never a gate.

``compute_health`` reads the finished results plus run metadata and returns facts
(always printed) and warnings (suspicious patterns). Nothing here touches a verdict,
a track or the rank: it only reads ``Result`` objects.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from statistics import median

from .providers import SEC_RETRY_PREFIXES

# Thresholds are deliberately blunt; a warning means "look", not "wrong".
ASSUMED_ZERO_SHARE = 0.10   # warn when >= 10% of evaluated names (and >= 5 names)
ASSUMED_ZERO_MIN = 5
HISTORY_SECTOR_MIN = 3      # warn when one sector has >= 3 INSUFFICIENT_HISTORY names ...
HISTORY_SECTOR_SHARE = 0.70  # ... and >= 70% of all of them
SOURCING_CAUSE_MIN = 2      # skips sharing one cause before it warns
SOURCE_CHANGE_SHARE = 0.50  # one cause for more than half the attempted names ...
SOURCE_CHANGE_MIN = 5       # ... and >= 5 names: the source moved, not the companies (#84)
CAPEX_GAP_SHARE = 0.04      # the structural capex gap: >= 4% of attempted names ...
CAPEX_GAP_MIN = 5           # ... and >= 5 names
EXAMPLE_TICKERS = 5
ANNUAL_BASIS_SHARE = 0.50
PEG_MIN_SAMPLE = 10
PEG_MEDIAN_BAND = (0.7, 1.8)    # plausible median PEG of a screened universe
PEG_LOW = 0.5
PEG_LOW_SHARE = 0.35
FX_SCALE_BAND = (0.5, 2.0)      # consensus-implied vs TTM earnings ratio (#46 audit)
STALE_AGE_DAYS = 30

#: Yahoo publishes no capex line for some REITs (with VEEV, 9 of 518 names on 2026-11-23,
#: 1.7%), so this skip cause is expected at a low level. Banks and insurers without one
#: are NOT_APPLICABLE, not skipped (#9). Counting them it was 22 (4.2%), so the share also
#: catches Yahoo dropping their industry labels.
CAPEX_GAP_CAUSE = "annual capex unavailable from yfinance"
#: A company that reports SBC lacks it for the period used (#90, D29). A few names do every
#: month (FANG, MELI, RSG in both 2026 snapshots), so this cause warns only from 5 names.
SBC_GAP_CAUSE = "recently reported SBC missing from yfinance"
SBC_GAP_MIN = 5

# Provider note texts, matched here; the tests build them through the provider code.
_FX_NOTE = re.compile(r"consensus EPS converted (\w+)->(\w+) at ([\d.]+)")
_ANNUAL_NOTE = re.compile(r"metrics on ANNUAL basis \((.*)\)$")
_SEC_FAILED, _SEC_OFF = SEC_RETRY_PREFIXES
_SEC_FILLED = re.compile(r"Q \d{4}-\d{2}-\d{2} .+ from SEC ")
_SEC_NO_FACT = "SEC has no usable fact"
_DATE = r"\d{4}-\d{2}-\d{2}"


@dataclass
class DataHealth:
    facts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """Printable/exportable lines: facts first, then each warning."""
        return self.facts + [f"WARNING: {w}" for w in self.warnings]


def _age_days(as_of: str, run_date: str) -> int | None:
    try:
        return (date.fromisoformat(run_date) - date.fromisoformat(as_of)).days
    except (TypeError, ValueError):
        return None


def _generic(text: str) -> str:
    """``text`` without its dates and numbers, so equal causes compare equal."""
    text = re.sub(rf" for {_DATE}", "", text)
    text = re.sub(_DATE, "DATE", text)
    return re.sub(r"\b\d+(?:[.,]\d+)*\b", "N", text)


def _skip_cause(s) -> str:
    """A skip reason without the ticker, dates and numbers."""
    reason = s.reason.removeprefix(f"{s.ticker}: ")
    # FMP names the ticker inside the message too ("... on 'quote/APH'").
    return _generic(re.sub(rf"\b{re.escape(s.ticker)}\b", "TICKER", reason))


def _examples(tickers: list[str]) -> str:
    more = len(tickers) - EXAMPLE_TICKERS
    return ", ".join(tickers[:EXAMPLE_TICKERS]) + (f", +{more} more" if more > 0 else "")


def _annual_cause(r) -> str:
    """Why an annual-basis name is not on TTM, dates stripped."""
    for note in r.company.low_confidence:
        m = _ANNUAL_NOTE.match(note)
        if m:
            return _generic(m.group(1))
    return "cause not recorded"


def _sec_outcome(r) -> str | None:
    """The name's one SEC-fill outcome (D25): failed > off > filled > no usable fact."""
    notes = r.company.low_confidence
    if any(n.startswith(_SEC_FAILED) for n in notes):
        return "failed"
    if any(n.startswith(_SEC_OFF) for n in notes):
        return "off"
    if any(_SEC_FILLED.match(n) for n in notes):
        return "filled"
    if any(n.startswith(_SEC_NO_FACT) for n in notes):
        return "no usable fact"
    return None


def _fx_scale(r) -> tuple[str, float, float | None] | None:
    """``(pair, rate, ratio)`` for a currency-converted consensus, else None.

    ratio = consensus FY0 EPS x FX x market cap / price vs TTM net income; None when
    an input is missing or net income is not positive (never guessed).
    """
    for note in r.company.low_confidence:
        m = _FX_NOTE.search(note)
        if not m:
            continue
        c = r.company
        rate = float(m.group(3))
        ratio = None
        if (c.eps_fy0 and c.current_price and c.current_price > 0
                and c.market_cap > 0 and c.net_income_ttm > 0):
            ratio = c.eps_fy0 * rate * c.market_cap / c.current_price / c.net_income_ttm
        return f"{m.group(1)}->{m.group(2)}", rate, ratio
    return None


def compute_health(results, skipped, *, source: str, as_of: str, stale: bool,
                   run_date: str, provider: str = "yfinance") -> DataHealth:
    h = DataHealth()
    attempted = len(results) + len(skipped)
    # A balance-sheet financial (#9) was never screened: its inputs say nothing about the
    # run's metrics, so every figure below covers the screened names only.
    screened = [r for r in results if not r.not_applicable]
    not_applicable = len(results) - len(screened)
    results = screened
    n = len(results)

    # constituents
    age = _age_days(as_of, run_date)
    age_s = "unknown age" if age is None else f"{age} days old"
    h.facts.append(f"constituents: {source}, as-of {as_of} ({age_s})"
                   f"{', STALE' if stale else ''}")
    if stale:
        h.warnings.append(f"STALE constituents list ({age_s}); membership may have "
                          f"changed")
    elif age is not None and age > STALE_AGE_DAYS:
        h.warnings.append(f"constituents list is {age} days old")

    # sourcing
    timeouts = sum("timed out" in s.reason for s in skipped)
    h.facts.append(f"evaluated: {n}; not applicable: {not_applicable}; "
                   f"could not source: {len(skipped)}; timeouts: {timeouts}")
    if timeouts:
        h.warnings.append(f"{timeouts} fetch timeout(s): a re-run may recover them")
    causes: dict[str, list[str]] = {}
    for s in skipped:
        causes.setdefault(_skip_cause(s), []).append(s.ticker)
    for cause, names in sorted(causes.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        k = len(names)
        listed = ", ".join(names) if cause == SBC_GAP_CAUSE else _examples(names)
        h.facts.append(f"could not source, {cause}: {k} ({listed})")
        if "timed out" in cause:
            continue  # the timeout warning above covers these
        if (provider == "yfinance" and k >= SOURCE_CHANGE_MIN
                and k / attempted > SOURCE_CHANGE_SHARE):
            h.warnings.append(f"{k} of {attempted} names skipped for one cause, {cause}: "
                              f"the data source probably changed; check the yfinance "
                              f"version")
        elif cause == CAPEX_GAP_CAUSE:
            if k >= CAPEX_GAP_MIN and k / attempted >= CAPEX_GAP_SHARE:
                h.warnings.append(f"{k} of {attempted} names ({100 * k / attempted:.0f}%) "
                                  f"skipped, {cause}: more than the usual REIT gap; "
                                  f"check that banks and insurers still carry an "
                                  f"industry label")
        elif k >= (SBC_GAP_MIN if cause == SBC_GAP_CAUSE else SOURCING_CAUSE_MIN):
            h.warnings.append(f"{k} names skipped for the same cause, {cause}: "
                              f"{', '.join(names)}")

    # applicability (#9): a lender that lost its label is screened like any other name
    unchecked = [r for r in results if r.applicability_note]
    kept = sorted(r.ticker for r in unchecked if r.passed or r.watchlist)
    h.facts.append(f"applicability not checked: {len(unchecked)}"
                   + (f" (PASS/WATCHLIST: {', '.join(kept)})" if kept else ""))
    if kept:
        h.warnings.append(f"applicability not checked for {len(kept)} PASS/WATCHLIST "
                          f"name(s), {', '.join(kept)}: could be a balance-sheet "
                          f"financial (D2); check the sector and industry")

    # assumed-zero fields
    for label, attr in (("SBC", "sbc_assumed_zero"),
                        ("goodwill", "goodwill_assumed_zero"),
                        ("total debt", "debt_assumed_zero")):
        zero = [r for r in results if getattr(r.company, attr)]
        k = len(zero)
        kept = sorted(r.ticker for r in zero if r.passed or r.watchlist)
        h.facts.append(f"{label} assumed 0: {k}"
                       + (f" (PASS/WATCHLIST: {', '.join(kept)})" if kept else ""))
        if k >= ASSUMED_ZERO_MIN and k >= ASSUMED_ZERO_SHARE * n:
            h.warnings.append(f"{label} assumed 0 for {k} of {n} names "
                              f"({100 * k / n:.0f}%): source may be dropping the line")

    # Total Revenue against cost + gross profit (D27); None = provider doesn't check
    if any(r.company.revenue_check for r in results):
        for state, label in (
                ("corrected", "revenue from Cost Of Revenue + Gross Profit (Total Revenue "
                              "wrong or absent)"),
                ("not checked", "revenue not cross-checked (no cost or gross profit rows)")):
            hit = [r for r in results if r.company.revenue_check == state]
            kept = sorted(r.ticker for r in hit if r.passed or r.watchlist)
            h.facts.append(f"{label}: {len(hit)}"
                           + (f" (PASS/WATCHLIST: {', '.join(kept)})" if kept else ""))

    # insufficient history by sector
    insuff = Counter(r.sector for r in results if r.insufficient_history)
    total_insuff = sum(insuff.values())
    if total_insuff:
        h.facts.append("INSUFFICIENT_HISTORY: " + ", ".join(
            f"{s} {k}" for s, k in insuff.most_common()))
        top, k = insuff.most_common(1)[0]
        if k >= HISTORY_SECTOR_MIN and k / total_insuff >= HISTORY_SECTOR_SHARE:
            h.warnings.append(f"{k} of {total_insuff} INSUFFICIENT_HISTORY names are in "
                              f"{top}: likely a sector-wide data gap")

    # basis mix
    basis = Counter(r.basis or "unknown" for r in results)
    if n:
        h.facts.append("basis: " + ", ".join(f"{b} {k}" for b, k in basis.most_common()))
        if basis["annual"] >= ANNUAL_BASIS_SHARE * n and n >= ASSUMED_ZERO_MIN:
            h.warnings.append(f"{basis['annual']} of {n} names on the annual basis: "
                              f"quarterly statements may be missing")
    annual = Counter(_annual_cause(r) for r in results if r.basis == "annual")
    if annual:
        h.facts.append("annual basis by cause: " + "; ".join(
            f"{cause} ({k})" for cause, k in annual.most_common()))

    # growth basis (D22) and SEC fill (D25), each name counted once
    if n:
        growth = Counter(r.growth_basis or "not computed" for r in results)
        h.facts.append("growth basis: " + ", ".join(
            f"{b} {k}" for b, k in growth.most_common()))
        fill = Counter(_sec_outcome(r) for r in results)
        h.facts.append("SEC fill: " + ", ".join(
            f"{o} {fill[o]}" for o in ("filled", "no usable fact", "failed", "off")))
        if fill["failed"] or fill["off"]:
            h.warnings.append(f"SEC fill failed for {fill['failed']} and was off for "
                              f"{fill['off']} name(s) with a gap in Yahoo's quarters: "
                              f"check SEC_USER_AGENT and re-run")

    # PEG distribution
    pegs = [r.peg for r in results if r.peg is not None]
    if pegs:
        med = median(pegs)
        low = sum(p < PEG_LOW for p in pegs) / len(pegs)
        h.facts.append(f"PEG median {med:.2f}; {100 * low:.0f}% below {PEG_LOW} "
                       f"({len(pegs)} names)")
        if len(pegs) >= PEG_MIN_SAMPLE:
            lo, hi = PEG_MEDIAN_BAND
            if not lo <= med <= hi:
                h.warnings.append(f"PEG median {med:.2f} outside the plausible band "
                                  f"{lo}-{hi}")
            if low > PEG_LOW_SHARE:
                h.warnings.append(f"{100 * low:.0f}% of PEGs below {PEG_LOW}: check "
                                  f"consensus growth inputs")

    # currency-converted consensus
    for r in results:
        fx = _fx_scale(r)
        if fx is None:
            continue
        pair, rate, ratio = fx
        ratio_s = "n/a" if ratio is None else f"{ratio:.2f}"
        h.facts.append(f"FX-converted consensus: {r.ticker} {pair} at {rate:.4f}, "
                       f"earnings-scale ratio {ratio_s}")
        if ratio is not None and not FX_SCALE_BAND[0] <= ratio <= FX_SCALE_BAND[1]:
            h.warnings.append(f"{r.ticker} earnings-scale ratio {ratio:.2f} outside "
                              f"{FX_SCALE_BAND[0]}-{FX_SCALE_BAND[1]}: manual review "
                              f"(possible ADR-ratio error)")
    return h
