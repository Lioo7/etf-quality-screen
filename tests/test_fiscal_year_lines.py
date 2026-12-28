"""Every annual figure comes from the matched fiscal years (#90, D29).

A line missing in the matched year is a dated skip (capex, net income, diluted shares, and
SBC the company reported recently), a flagged zero (SBC otherwise) or a flagged unknown
(operating income), never an older year's value.
"""

from math import isnan

import pytest

from etf_screen.cli import Skipped
from etf_screen.health import CAPEX_GAP_CAUSE, _skip_cause
from etf_screen.providers import DataUnavailable, _extract_yf
from etf_screen.screen import ScreenStatus, evaluate
from test_revenue_cross_check import _annual3
from test_sec_fill import NAN, USD, _frame, _q

DATES = ("2025-12-31", "2024-12-31", "2023-12-31")


def _gap(line, *years, rev=(500, 400, 350), ocf=(130, 118, 100)):
    """Three complete fiscal years, with ``line`` empty in ``years`` (0 = newest)."""
    a_inc, a_cf = (df.astype(float) for df in _annual3(list(rev), list(ocf)))
    frame = a_inc if line in a_inc.index else a_cf
    for y in years:
        frame.loc[line, frame.columns[y]] = NAN
    return a_inc, a_cf


def _build(a_inc, a_cf, q_inc=None, q_cf=None, info=USD):
    return _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, q_cf=q_cf, a_cf=a_cf, info=info)


# --- required lines: a dated skip -----------------------------------------------------
@pytest.mark.parametrize("line, year, name", [
    ("Net Income", 0, "net income"),
    ("Diluted Average Shares", 0, "diluted shares"),
    ("Diluted Average Shares", 1, "diluted shares"),  # never FY2025 against FY2023
])
def test_required_line_missing_in_a_matched_year_is_a_dated_skip(line, year, name):
    with pytest.raises(DataUnavailable) as exc:
        _build(*_gap(line, year))
    assert str(exc.value) == f"TST: annual {name} missing for {DATES[year]} from yfinance"


def test_capex_missing_in_the_matched_year_is_a_dated_skip_in_the_usual_capex_cause():
    with pytest.raises(DataUnavailable) as exc:
        _build(*_gap("Capital Expenditure", 0))
    assert str(exc.value) == "TST: annual capex unavailable from yfinance for 2025-12-31"
    # Data health counts it with the names that have no capex row (ABNB with the REITs).
    assert _skip_cause(Skipped("TST", str(exc.value))) == CAPEX_GAP_CAUSE


@pytest.mark.parametrize("line", ["Capital Expenditure", "Net Income"])
def test_a_gap_in_an_older_year_does_not_matter(line):
    c = _build(*_gap(line, 1))
    assert (c.capex_ttm, c.net_income_ttm) == (18, 70)


def test_lines_follow_the_matched_year_not_the_newest_column():
    # FY2025 has no cash flow yet, so every line is FY2024's although the income
    # statement already shows FY2025.
    c = _build(*_gap("Capital Expenditure", ocf=(NAN, 118, 100)))
    assert (c.revenue_ttm, c.ocf_ttm, c.capex_ttm, c.sbc_ttm) == (400, 118, 15, 8)
    assert (c.net_income_ttm, c.operating_income) == (55, 80)
    assert (c.diluted_shares_now, c.diluted_shares_prior) == (11, 12)


def test_balance_sheet_financial_without_the_years_capex_is_unknown_capex():
    # TFC / APO: NOT_APPLICABLE needs no capex, but an old one must not stand in.
    c = _build(*_gap("Capital Expenditure", 0), info={
        **USD, "sector": "Financial Services", "industry": "Banks - Regional"})
    assert isnan(c.capex_ttm)
    assert evaluate(c).status is ScreenStatus.NOT_APPLICABLE


# --- SBC: zero only for a company that doesn't report it ---------------------------------
SBC = "Stock Based Compensation"
FY = [f"{y}-12-31" for y in range(2025, 2020, -1)]
SBC_SKIP = "TST: recently reported SBC missing from yfinance for {}"


def _sbc_years(*sbc):
    """Five complete fiscal years, FY2025 first, with these annual SBC values."""
    a_inc = _frame({"Total Revenue": [500., 400., 350., 300., 260.],
                    "Diluted Average Shares": [10.] * 5, "Net Income": [70.] * 5,
                    "Operating Income": [90.] * 5}, FY)
    a_cf = _frame({"Operating Cash Flow": [130.] * 5, "Capital Expenditure": [-18.] * 5,
                   SBC: list(sbc)}, FY)
    return a_inc, a_cf


def _q_sbc(*sbc):
    """Quarterly frames with these SBC cells, or without the row."""
    q_inc, q_cf = _q(**({SBC: list(sbc)} if sbc else {}))
    return {"q_inc": q_inc, "q_cf": q_cf if sbc else q_cf.drop(index=SBC)}


def _skip_reason(*args, **kw):
    with pytest.raises(DataUnavailable) as exc:
        _build(*args, **kw)
    return str(exc.value)


@pytest.mark.parametrize("sbc", [(NAN, 8, 7, 6, 5), (NAN, NAN, 7, NAN, NAN)])
def test_sbc_reported_in_the_two_years_before_is_a_dated_skip(sbc):
    assert _skip_reason(*_sbc_years(*sbc)) == SBC_SKIP.format("2025-12-31")


@pytest.mark.parametrize("sbc", [
    (NAN, NAN, NAN, 6, 5), (NAN, NAN, NAN, NAN, 5),  # an older value alone (CMI, CINF)
    (NAN, 0, 0, 0, 0)])                              # a reported zero is no SBC
def test_sbc_not_reported_recently_is_a_dated_assumed_zero(sbc):
    c = _build(*_sbc_years(*sbc))
    assert c.sbc_ttm == 0 and c.sbc_assumed_zero
    assert "annual SBC missing for 2025-12-31 - assumed 0" in c.low_confidence


def test_sbc_never_reported_is_the_flagged_zero():
    a_inc, a_cf = _sbc_years(*[NAN] * 5)
    for cf in (a_cf, a_cf.drop(index=SBC)):
        c = _build(a_inc, cf)
        assert c.sbc_ttm == 0 and c.sbc_assumed_zero
        assert "SBC not reported by source - assumed 0" in c.low_confidence


def test_a_shown_quarter_proves_sbc_on_the_annual_basis_too():
    # The quarterly capex gap makes the name annual; its quarters still show SBC.
    q = _q_sbc(2, 2, 2, 2, 2)
    q["q_cf"] = q["q_cf"].drop(index="Capital Expenditure")
    assert _skip_reason(*_sbc_years(*[NAN] * 5), **q) == SBC_SKIP.format("2025-12-31")


@pytest.mark.parametrize("quarters, when", [
    ((), "2026-09-30"),                    # no quarterly row (MELI)
    ((2, NAN, 2, 2, 2), "2026-06-30"),     # one hole
    ((NAN, NAN, NAN, NAN, 2), "2026-09-30")])
def test_quarterly_gap_with_recent_annual_sbc_and_no_usable_annual_basis_skips(quarters, when):
    # Usable or not, FY2025 has no SBC: the annual basis cannot supply it (FANG, RSG).
    assert _skip_reason(*_sbc_years(NAN, 8, 7, 6, 5), **_q_sbc(*quarters)) == (
        SBC_SKIP.format(when))


@pytest.mark.parametrize("line", ["Capital Expenditure", "Net Income",
                                  "Diluted Average Shares"])
def test_quarterly_gap_skips_for_sbc_when_the_matched_year_lacks_another_line(line):
    # FY2025 SBC is reported, but the year cannot carry the name.
    assert _skip_reason(*_gap(line, 0), **_q_sbc()) == SBC_SKIP.format("2026-09-30")


def test_quarterly_gap_shown_only_by_another_quarter_skips():
    a_inc, a_cf = _sbc_years(*[NAN] * 5)
    q = _q_sbc(NAN, NAN, NAN, NAN, 2)
    assert _skip_reason(a_inc, a_cf, **q) == SBC_SKIP.format("2026-09-30")


def test_quarterly_gap_with_only_old_annual_sbc_stays_ttm_with_the_flagged_zero():
    c = _build(*_sbc_years(NAN, NAN, NAN, NAN, 5), **_q_sbc())
    assert c.basis == "TTM" and c.sbc_ttm == 0 and c.sbc_assumed_zero


@pytest.mark.parametrize("q", [{}, _q_sbc()])
def test_a_not_applicable_name_is_never_skipped_for_sbc(q):
    c = _build(*_sbc_years(NAN, 8, 7, 6, 5), **q, info={
        **USD, "sector": "Financial Services", "industry": "Banks - Regional"})
    assert c.sbc_assumed_zero
    assert evaluate(c).status is ScreenStatus.NOT_APPLICABLE


# --- operating income: advisory, unknown -------------------------------------------------
def test_ebit_missing_in_the_matched_year_is_unknown_with_a_dated_note():
    c = _build(*_gap("Operating Income", 0))
    assert isnan(c.operating_income)
    assert ("operating income (EBIT) missing for 2025-12-31 - ROIC not computable"
            in c.low_confidence)
