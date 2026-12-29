"""Tests for the informational fragility notes (#98, D31).

How much a PASS or WATCHLIST verdict leans on fragile numbers: the PEG cushion and EPS
range, the tax rate, last-quarter SBC and receivables. Advisory: the regression test at
the bottom proves verdicts, tracks, reasons and rank are identical whatever they say.
"""

from dataclasses import asdict, replace
from math import inf, isnan

import pandas as pd
import pytest

from etf_screen import cli, screen
from etf_screen.cache import DiskCache
from etf_screen.export import COLUMNS, build_rows
from etf_screen.overrides import _INFORMATIONAL, _REQUIRED, apply_override
from etf_screen.providers import _COMPANY_FIELDS, MockProvider, _extract_yf
from etf_screen.screen import PEG_MAX, ScreenStatus, evaluate, fragility, rank
from test_screen import ACCEPTANCE, make
from test_ttm_gaps import FY, QUARTERS, _a, _frame, _q

NAN = float("nan")
FIELDS = ("eps_fy1_low", "eps_fy1_high", "eps_fy1_30d_ago", "eps_fy1_90d_ago",
          "tax_provision", "pretax_income", "sbc_latest_q", "receivables_latest_q",
          "receivables_year_ago_q")
EXPORTED = ("peg_cushion_pct", "eps_fy1_low", "eps_fy1_high", "peg_at_low", "peg_at_high",
            "eps_fy1_rev_30d_pct", "eps_fy1_rev_90d_pct", "tax_rate_pct",
            "sbc_latest_q_pct", "receivables_to_rev_chg_pts", "fragility_notes")
#: Nothing flagged: tax 20%, SBC 5.0% in both windows, receivables 50% -> 50% of revenue.
QUIET = dict(eps_fy0=2.5, eps_fy1=3.0, estimate_currency="USD", fy1_analysts=12,
             eps_fy1_low=2.8, eps_fy1_high=3.4, eps_fy1_30d_ago=3.2, eps_fy1_90d_ago=2.4,
             tax_provision=50.0, pretax_income=250.0, revenue_latest_q=300.0,
             revenue_year_ago_q=200.0, sbc_latest_q=15.0, receivables_latest_q=150.0,
             receivables_year_ago_q=100.0)


def _co(ticker="TST", mcap=5000, **kw):
    """PASS on Track A at the default cap, WATCHLIST at 30000: forward P/E 30, growth 20%."""
    c = make(ticker, 1000, 700, 400, 50, 50, 1000, 1000, mcap, 30.0, 20.0, net_income=200)
    return replace(c, **{"basis": "TTM", **QUIET, **kw})


def _f(**kw):
    return fragility(evaluate(_co(**kw)))


# --- PEG cushion --------------------------------------------------------------
# (PEG, FY0, FY1, cushion %) from the 2026-12-28 export, checked by hand in the issue.
@pytest.mark.parametrize("peg,fy0,fy1,expected", [
    (0.85, 22.95, 25.88, 6.2), (0.74, 5.49, 6.72, 10.7), (0.58, 9.65, 12.16, 13.7),
    (0.10, 28.27, 35.32, 18.7), (1.88, 20.04, 23.18, 0.7), (1.60, 1.71, 2.57, 5.2)])
def test_cushion_matches_the_reference_figures(peg, fy0, fy1, expected):
    growth = 100 * (fy1 / fy0 - 1)
    c = _co(forward_pe=peg * growth, forward_eps_growth=growth, eps_fy0=fy0, eps_fy1=fy1)
    assert fragility(evaluate(c)).peg_cushion_pct == pytest.approx(expected, abs=0.05)


def test_peg_is_exactly_the_ceiling_after_the_cushion_is_used_up():
    k = 1 - _f().peg_cushion_pct / 100
    price = 30.0 * 3.0
    eps = 3.0 * k
    assert (price / eps) / (100 * (eps / 2.5 - 1)) == pytest.approx(PEG_MAX)


def test_cushion_is_zero_at_the_ceiling():
    assert _f(forward_pe=40.0).peg_cushion_pct == pytest.approx(0.0, abs=1e-9)


def test_cushion_not_available_says_why():
    pricey = _f(mcap=30000, forward_pe=90.0)
    assert pricey.peg_cushion_pct is None and "PEG 4.50 is already above 2" in pricey.cushion_cause
    track_b = fragility(evaluate(ACCEPTANCE["HyperGrowthNoProfit"]))
    assert track_b.peg_cushion_pct is None and "Track B" in track_b.cushion_cause


@pytest.mark.parametrize("pe,growth", [(100.0, 30.0), (40.0, 30.0), (40.0, -5.0)])
def test_track_b_never_shows_a_peg_it_was_not_judged_on(pe, growth):
    # Adjusted consensus EPS can be positive for a GAAP-unprofitable name.
    c = replace(ACCEPTANCE["HyperGrowthNoProfit"], forward_pe=pe, forward_eps_growth=growth,
                eps_fy0=1.0, eps_fy1=1 + growth / 100, eps_fy1_low=0.5, eps_fy1_high=2.0)
    r = evaluate(c)
    f = fragility(r)
    assert r.passed and r.track == "Track B"
    assert f.peg_cushion_pct is f.peg_low is f.peg_high is None
    assert f.cushion_cause == f.range_cause == "not available (PEG not used on Track B)"
    assert "above" not in cli.fragility_line(r)


@pytest.mark.parametrize("pe", [-45.0, -20.0, 0.0])
def test_a_non_positive_overridden_pe_has_no_cushion_and_never_raises(pe):
    c = apply_override(_co(), {"forward_pe": pe, "forward_eps_growth": 30.0})
    r = evaluate(c)
    assert r.pass_peg            # unchanged behavior of the gate; only the figure is dropped
    assert fragility(r).peg_cushion_pct is None
    assert build_rows([r], [], {})[0]["peg_cushion_pct"] == "N/A"
    assert "no positive forward P/E" in cli.fragility_line(r)


# --- EPS range ----------------------------------------------------------------
def test_peg_at_the_low_and_high_estimate():
    f = _f()
    assert f.peg_low == pytest.approx((90 / 2.8) / 12.0)
    assert f.peg_high == pytest.approx((90 / 3.4) / 36.0)


@pytest.mark.parametrize("low", [2.5, 2.0, 0.0, -1.0])
def test_a_low_estimate_at_or_below_fy0_has_no_peg(low):
    assert _f(eps_fy1_low=low).peg_low == inf


def test_missing_low_is_not_available_and_keeps_the_high():
    f = _f(eps_fy1_low=None)
    assert f.peg_low is None and f.peg_high is not None


def test_range_uses_the_verdict_pe_so_currency_conversion_carries_over():
    # Estimates in TWD: forward P/E 30 is already converted, the ratio needs no rate.
    f = _f(eps_fy0=80.0, eps_fy1=96.0, eps_fy1_low=88.0, estimate_currency="TWD")
    assert f.peg_low == pytest.approx((30 * 96 / 88) / 10.0)


@pytest.mark.parametrize("field", ["forward_pe", "forward_eps_growth", "eps_fy0", "eps_fy1"])
def test_overridden_peg_inputs_drop_the_range_but_not_the_cushion(field):
    c = _co()
    f = fragility(evaluate(apply_override(c, {field: getattr(c, field)})))
    assert f.peg_low is None and f.peg_high is None and "overrid" in f.range_cause
    assert f.peg_cushion_pct is not None  # read from the verdict's own P/E and growth


def test_revisions():
    f = _f()
    assert f.eps_rev_30d_pct == pytest.approx(-6.25)
    assert f.eps_rev_90d_pct == pytest.approx(25.0)
    for ago in (None, 0.0, -1.0):
        assert _f(eps_fy1_30d_ago=ago).eps_rev_30d_pct is None


# --- tax ----------------------------------------------------------------------
@pytest.mark.parametrize("tax,flagged", [(3.0, True), (-20.0, True), (12.4, True),
                                         (12.5, False), (50.0, False)])
def test_low_tax_note(tax, flagged):   # 12.5 / 250 = exactly 5%
    f = _f(tax_provision=tax)
    assert f.tax_rate_pct == pytest.approx(tax / 2.5)
    assert any("tax" in n for n in f.notes) is flagged


def test_tax_missing_or_pretax_loss_has_no_rate():
    for kw in ({"tax_provision": None}, {"pretax_income": None}):
        f = _f(**kw)
        assert f.tax_rate_pct is None and f.tax_cause == "not available"
    for pretax in (0.0, -10.0):
        f = _f(pretax_income=pretax)
        assert f.tax_rate_pct is None and f.tax_cause == "no rate (pretax loss)"
        assert f.notes == []


# --- SBC ----------------------------------------------------------------------
@pytest.mark.parametrize("sbc_q,flagged", [(18.0, True), (17.9, False), (9.0, False)])
def test_rising_sbc_note(sbc_q, flagged):   # 18 / 300 = 6.0% vs 5.0% TTM: exactly 1 point
    f = _f(sbc_latest_q=sbc_q)
    assert f.sbc_latest_q_pct == pytest.approx(sbc_q / 3)
    assert any("SBC" in n for n in f.notes) is flagged


def test_sbc_quarter_missing():
    for kw in ({"sbc_latest_q": None}, {"revenue_latest_q": None}, {"revenue_latest_q": 0.0}):
        f = _f(**kw)
        assert f.sbc_latest_q_pct is None and f.sbc_cause == "not available"
    assert _f(sbc_latest_q=None, basis="annual").sbc_cause == "not available (annual basis)"


def test_an_overridden_ttm_figure_is_not_compared_with_the_source_quarter():
    for field, value in (("sbc_ttm", 20.0), ("revenue_ttm", 1100.0)):
        f = fragility(evaluate(apply_override(_co(sbc_latest_q=24.0), {field: value})))
        assert f.sbc_latest_q_pct is None and "overridden" in f.sbc_cause
        assert f.checks == []
    both = apply_override(_co(), {"sbc_ttm": 20.0, "sbc_latest_q": 24.0})
    assert fragility(evaluate(both)).sbc_latest_q_pct == pytest.approx(8.0)


def test_annual_basis_never_shows_quarter_figures():
    f = _f(basis="annual", sbc_latest_q=60.0, receivables_latest_q=270.0)
    assert f.sbc_latest_q_pct is f.receivables_chg_pts is None and f.checks == []
    assert f.receivables_cause == "not available (annual basis)"


# --- receivables ----------------------------------------------------------------
@pytest.mark.parametrize("now,flagged", [(180.0, True), (179.0, False), (90.0, False)])
def test_receivables_note(now, flagged):   # 60% of revenue vs 50% a year ago: 10 points
    f = _f(receivables_latest_q=now)
    assert f.receivables_chg_pts == pytest.approx(now / 3 - 50)
    assert any("receivables" in n for n in f.notes) is flagged


def test_receivables_missing():
    for kw in ({"receivables_latest_q": None}, {"receivables_year_ago_q": None},
               {"revenue_year_ago_q": None}, {"revenue_year_ago_q": 0.0}):
        f = _f(**kw)
        assert f.receivables_chg_pts is None and f.receivables_cause == "not available"


# --- Yahoo extraction -------------------------------------------------------------
INFO = {"marketCap": 1_000_000, "shortName": "Test Co", "currentPrice": 90.0,
        "currency": "USD", "financialCurrency": "USD"}


def _bal(ar=(60, 55, 50, 45, 40), dates=QUARTERS):
    n = len(dates)
    rows = {"Cash And Cash Equivalents": [50] * n, "Total Debt": [20] * n,
            "Goodwill": [10] * n, "Total Assets": [500] * n, "Stockholders Equity": [300] * n}
    if ar is not None:
        rows["Accounts Receivable"] = list(ar)
    return _frame(rows, dates)


def _estimates():
    return pd.DataFrame({"avg": [2.5, 3.0], "low": [2.4, 2.8], "high": [2.6, 3.4],
                         "numberOfAnalysts": [12, 12], "currency": ["USD", "USD"]},
                        index=["0y", "+1y"])


def _trend():
    return pd.DataFrame({"current": [2.5, 3.0], "30daysAgo": [2.5, 3.2],
                         "90daysAgo": [2.4, 2.4]}, index=["0y", "+1y"])


def _yf(tax=(5, 5, 5, 5, 9), pretax=(25, 25, 25, 25, 9), sbc=(3, 2, 2, 2, 2), bal=None,
        trend=None, a_tax=True, **q_over):
    q_inc, q_cf = _q(**{"Stock Based Compensation": list(sbc), **q_over})
    if tax is not None:
        q_inc = pd.concat([q_inc, _frame({"Tax Provision": tax, "Pretax Income": pretax},
                                         QUARTERS)])
    a_inc, a_cf = _a()
    if a_tax:
        a_inc = pd.concat([a_inc, _frame({"Tax Provision": [14, 9],
                                          "Pretax Income": [84, 70]}, FY)])
    return _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, q_cf=q_cf, a_cf=a_cf, info=INFO,
                       q_bal=_bal() if bal is None else bal, estimates=_estimates(),
                       eps_trend=trend)


def test_yahoo_inputs_on_the_ttm_basis():
    c = _yf(trend=_trend())
    assert c.basis == "TTM"
    assert (c.eps_fy1_low, c.eps_fy1_high) == (2.8, 3.4)
    assert (c.eps_fy1_30d_ago, c.eps_fy1_90d_ago) == (3.2, 2.4)
    assert (c.tax_provision, c.pretax_income) == (20, 100)   # 4 window quarters, not 5
    assert c.sbc_latest_q == 3
    assert (c.receivables_latest_q, c.receivables_year_ago_q) == (60, 40)


def test_yahoo_annual_basis_reads_the_matched_year_and_no_quarter_figures():
    c = _yf(**{"Total Revenue": [130, NAN, 115, 110, 100]})
    assert c.basis == "annual"
    assert (c.tax_provision, c.pretax_income) == (14, 84)
    assert c.sbc_latest_q is c.receivables_latest_q is c.receivables_year_ago_q is None


def test_yahoo_missing_inputs_stay_unknown():
    c = _yf(tax=(5, NAN, 5, 5, 9), bal=_bal(ar=(60, 55, 50, 45, NAN)))
    assert c.basis == "TTM"            # an advisory gap never moves the basis
    assert c.tax_provision is None     # never a 3-quarter sum
    assert c.pretax_income == 100
    assert c.receivables_year_ago_q is None and c.receivables_latest_q is None
    assert c.eps_fy1_30d_ago is None and c.eps_fy1_90d_ago is None
    none = _yf(tax=None, a_tax=False, bal=_bal(ar=None))
    assert none.tax_provision is none.pretax_income is none.receivables_latest_q is None


def test_assumed_zero_sbc_has_no_quarter_figure():
    q_inc, q_cf = _q()
    a_inc, a_cf = _a(sbc=False)
    c = _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, a_cf=a_cf, info=INFO,
                    q_cf=q_cf.drop(index="Stock Based Compensation"))
    assert c.sbc_assumed_zero and c.sbc_latest_q is None   # "not available", never 0%


def test_new_inputs_never_change_the_other_fields():
    a, b = asdict(_yf(trend=_trend())), asdict(_yf(tax=None, a_tax=False, bal=_bal(ar=None)))
    assert {k: v for k, v in a.items() if k not in FIELDS and v == v} == \
           {k: v for k, v in b.items() if k not in FIELDS and v == v}


@pytest.mark.parametrize("estimates_ok", [True, False])
def test_eps_trend_is_read_only_after_a_successful_estimates_request(monkeypatch, estimates_ok):
    # After a failed one yfinance would send the request again, inside the fetch deadline.
    import sys
    import types

    from etf_screen import providers

    q_inc, q_cf = _q()
    a_inc, a_cf = _a()
    asked = []

    class Ticker:
        quarterly_income_stmt, income_stmt = q_inc, a_inc
        quarterly_cashflow, cashflow = q_cf, a_cf
        quarterly_balance_sheet, balance_sheet = _bal(), None
        info = {**INFO, "regularMarketTime": pd.Timestamp.now().timestamp()}

        def __init__(self, *_):
            pass

        @property
        def earnings_estimate(self):
            if not estimates_ok:
                raise ConnectionError("down")
            return _estimates()

        @property
        def eps_trend(self):
            asked.append(1)
            return _trend()

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    c = providers.YFinanceProvider(cache=None, fetch_timeout=0)._fetch_uncached("TST")
    assert bool(asked) is estimates_ok
    assert c.eps_fy1_30d_ago == (3.2 if estimates_ok else None)


# --- FMP ------------------------------------------------------------------------
def test_fmp_fills_the_range_and_tax(monkeypatch):
    from etf_screen.providers import FMPProvider
    from test_peg_basis import _FMP_EST, _fmp_provider
    est = [{**_FMP_EST[0]}, {**_FMP_EST[1], "estimatedEpsLow": 21.0, "estimatedEpsHigh": 27.0}]
    c = _fmp_provider(monkeypatch, est).fetch("FMP")
    assert (c.eps_fy1_low, c.eps_fy1_high) == (21.0, 27.0)
    assert c.tax_provision is None      # the fixture reports no tax lines
    plain = FMPProvider._get

    def with_tax(self, path, **params):
        rows = plain(self, path, **params)
        if path.startswith("income-statement") and params.get("period") == "quarter":
            return [{**q, "incomeTaxExpense": 4, "incomeBeforeTax": 24} for q in rows]
        return rows

    monkeypatch.setattr(FMPProvider, "_get", with_tax)
    c = FMPProvider(api_key="x", cache=None, fetch_timeout=0).fetch("FMP")
    assert (c.tax_provision, c.pretax_income) == (16, 96)
    assert c.sbc_latest_q is c.receivables_latest_q is c.eps_fy1_30d_ago is None


# --- field checklist, cache, export -------------------------------------------------
def test_fields_follow_the_adding_a_field_checklist():
    assert set(FIELDS) <= set(_COMPANY_FIELDS) and set(FIELDS) <= _INFORMATIONAL
    assert not set(FIELDS) & _REQUIRED
    assert set(EXPORTED) <= set(COLUMNS)


def test_cache_round_trip(tmp_path, monkeypatch):
    import etf_screen.cache as cache_mod
    monkeypatch.setattr(cache_mod, "CACHE_ROOT", tmp_path)
    provider = MockProvider(cache=DiskCache("mock"))
    first = provider.fetch("DURABLE")
    assert first.eps_fy1_low is not None and provider.fetch("DURABLE") == first


def test_export_row():
    noisy = _co(tax_provision=3.0, sbc_latest_q=21.0, receivables_latest_q=195.0,
                eps_fy1_low=2.0)
    blank = _co("BLK", **dict.fromkeys(FIELDS))
    rejected = replace(noisy, ticker="REJ", total_debt=9000.0)
    rows = {r["ticker"]: r for r in
            build_rows([evaluate(c) for c in (noisy, blank, rejected)], [], {})}
    n = rows["TST"]
    assert n["peg_at_low"] == "EPS falls" and n["peg_at_high"] == "0.74"
    assert (n["tax_rate_pct"], n["sbc_latest_q_pct"], n["receivables_to_rev_chg_pts"]) == (
        "1.2", "7.0", "15.0")
    assert (n["eps_fy1_rev_30d_pct"], n["eps_fy1_rev_90d_pct"]) == ("-6.2", "25.0")
    assert n["fragility_notes"].count(";") == 2
    for col in EXPORTED:
        if col not in ("peg_cushion_pct", "fragility_notes"):
            assert rows["BLK"][col] == "N/A"
    assert rows["BLK"]["fragility_notes"] == ""
    # Numbers for every screened name; notes only where a verdict leans on them.
    assert rows["REJ"]["status"] == "REJECTED"
    assert rows["REJ"]["tax_rate_pct"] == "1.2" and rows["REJ"]["fragility_notes"] == ""


@pytest.mark.parametrize("name", ["PRE", "BANK"])
def test_unscreened_names_have_no_figures(name):
    c = replace(_co(), revenue_ttm=0.0) if name == "PRE" else replace(
        _co(), sector="Financial Services", industry="Banks - Regional")
    (row,) = build_rows([evaluate(c)], [], {})
    assert row["status"] in ("PRE_REVENUE", "NOT_APPLICABLE")
    assert row["tax_rate_pct"] == row["peg_cushion_pct"] == "N/A"


# --- report -------------------------------------------------------------------------
def _run(monkeypatch, capsys, companies):
    by = {c.ticker: c for c in companies}
    monkeypatch.setattr(MockProvider, "fetch", lambda self, t: by[t])
    args = cli.build_parser().parse_args(
        ["--provider", "mock", "--tickers", ",".join(by), "--consistency-years", "0"])
    assert cli.run(args) == 0
    return capsys.readouterr().out


def test_report_section(monkeypatch, capsys):
    out = _run(monkeypatch, capsys, [
        _co("CALM"), _co("HOTT", tax_provision=3.0, sbc_latest_q=21.0, eps_fy1_low=2.0,
                         receivables_latest_q=195.0),
        _co("BLNK", **dict.fromkeys(FIELDS)), _co("WTCH", mcap=30000),
        replace(_co("DEBT"), total_debt=9000.0)])
    section = out.split("\nFragility (4)")[1].split("\n\n")[0]
    line = {x.split()[0]: x for x in section.splitlines()[1:]}
    assert set(line) == {"CALM", "HOTT", "BLNK", "WTCH"}       # never a rejected name
    calm = line["CALM"]
    assert calm.index("PEG cushion") < calm.index("PEG at low / average / high")
    assert "receivables +0.0 points" in calm                   # shown, flagged or not
    assert "check:" not in calm
    assert "EPS falls" in line["HOTT"]
    assert "check: low tax, SBC rising, receivables" in line["HOTT"]
    assert line["BLNK"].count("not available") >= 4
    assert "WATCHLIST" in line["WTCH"]


def test_no_section_without_pass_or_watchlist(monkeypatch, capsys):
    out = _run(monkeypatch, capsys, [replace(_co("DEBT"), total_debt=9000.0)])
    assert "Fragility" not in out


# --- HARD INVARIANT: the notes never change a verdict or the rank ---------------------
def _signature(companies, **kw):
    rs = [evaluate(c, **kw) for c in companies]
    return ([(r.ticker, r.status, r.passed, r.track, r.reasons, r.unlock_ps_price,
              r.unlock_peg_price, r.peg) for r in rs],
            [r.ticker for r in rank(rs)], [r.ticker for r in rank(rs, mode="sector-relative")],
            [fragility(r).notes for r in rs])


@pytest.mark.parametrize("kw", [
    {}, {"consistency_years": 3, "consistency_mode": "strict"},
    {"consistency_years": 3, "consistency_mode": "trend"}])
def test_notes_do_not_change_verdicts_or_rank(monkeypatch, kw):
    companies = [MockProvider().fetch(t) for t in MockProvider.DATA]
    companies += list(ACCEPTANCE.values())
    companies += [_co("A"), _co("W", mcap=30000), replace(_co("DEBT"), total_debt=9000.0)]
    extreme = dict(eps_fy1_low=-5.0, eps_fy1_high=99.0, eps_fy1_30d_ago=50.0,
                   eps_fy1_90d_ago=0.01, tax_provision=-900.0, pretax_income=1.0,
                   sbc_latest_q=1e9, receivables_latest_q=1e9, receivables_year_ago_q=0.0)
    quarter = dict(revenue_latest_q=300.0, revenue_year_ago_q=200.0)
    base = [replace(c, **quarter) for c in companies]
    *unknown, quiet = _signature([replace(c, **dict.fromkeys(FIELDS)) for c in base], **kw)
    *known, loud = _signature([replace(c, **extreme) for c in base], **kw)
    assert not any(quiet) and any(len(n) == 3 for n in loud)   # the inputs really differ
    assert unknown == known

    # Same names, every threshold forced on and then off.
    for name, on, off in (("LOW_TAX_RATE_MAX", inf, -inf), ("SBC_RISING_MIN_PTS", -inf, inf),
                          ("RECEIVABLES_RISE_MIN_PTS", -inf, inf)):
        monkeypatch.setattr(screen, name, on)
        *with_note, notes_on = _signature(base, **kw)
        monkeypatch.setattr(screen, name, off)
        *without, notes_off = _signature(base, **kw)
        assert notes_on != notes_off
        assert with_note == without


def test_fragility_does_not_mutate_the_result():
    r = evaluate(_co(tax_provision=3.0))
    before = asdict(r)
    fragility(r)
    assert asdict(r) == before and r.status is ScreenStatus.PASS
    assert not isnan(r.growth)
