"""Every annual figure comes from the matched fiscal years (#90, D29).

A line missing in the matched year is a dated skip (capex, net income, diluted shares),
a flagged zero (SBC) or a flagged unknown (operating income), never an older year's value.
"""

from math import isnan

import pytest

from etf_screen.cli import Skipped
from etf_screen.health import CAPEX_GAP_CAUSE, _skip_cause
from etf_screen.providers import DataUnavailable, _extract_yf
from etf_screen.screen import ScreenStatus, evaluate
from test_revenue_cross_check import _annual3
from test_sec_fill import NAN, USD, _q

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


# --- SBC: the sanctioned zero, flagged with the year ------------------------------------
def test_sbc_missing_in_the_matched_year_is_a_dated_assumed_zero():
    c = _build(*_gap("Stock Based Compensation", 0))
    assert c.sbc_ttm == 0 and c.sbc_assumed_zero
    assert "annual SBC missing for 2025-12-31 - assumed 0" in c.low_confidence


def test_quarterly_sbc_gap_keeps_ttm_when_the_matched_year_has_none_either():
    # #58 moves a name to annual for its reported SBC; FY2024's is not FY2025's (FANG).
    q_inc, q_cf = _q(**{"Stock Based Compensation": [NAN, 2, 2, 2, 2]})
    c = _build(*_gap("Stock Based Compensation", 0), q_inc=q_inc, q_cf=q_cf)
    assert c.basis == "TTM" and c.sbc_assumed_zero
    assert "quarterly SBC missing for 2026-09-30 - assumed 0" in c.low_confidence


@pytest.mark.parametrize("line", ["Capital Expenditure", "Net Income",
                                  "Diluted Average Shares"])
def test_quarterly_sbc_gap_keeps_ttm_when_the_matched_year_cannot_carry_the_name(line):
    q_inc, q_cf = _q()
    c = _build(*_gap(line, 0), q_inc=q_inc, q_cf=q_cf.drop(index="Stock Based Compensation"))
    assert c.basis == "TTM" and c.sbc_assumed_zero


# --- operating income: advisory, unknown -------------------------------------------------
def test_ebit_missing_in_the_matched_year_is_unknown_with_a_dated_note():
    c = _build(*_gap("Operating Income", 0))
    assert isnan(c.operating_income)
    assert ("operating income (EBIT) missing for 2025-12-31 - ROIC not computable"
            in c.low_confidence)
