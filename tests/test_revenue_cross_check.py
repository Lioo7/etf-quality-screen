"""Yahoo statement repairs before extraction (#84, D27).

1. Total Revenue is checked against Cost Of Revenue + Gross Profit; a name that
   disagrees anywhere reads the sum everywhere, never a mix of two definitions.
2. The annual basis uses only fiscal years with both revenue and operating cash flow.
3. An absent Operating Cash Flow row is Free Cash Flow minus (negative) capex.
"""

import time

import pandas as pd
import pytest

from etf_screen.providers import (_COMPANY_FIELDS, DataUnavailable, YFinanceProvider,
                                  _extract_yf, _repair_statements)
from etf_screen.screen import Company
from test_sec_fill import (NAN, QUARTERS, REV_FACTS, REVENUE, USD, FakeSec, _a, _facts,
                           _frame, _q)

CORRECTED = "Total Revenue replaced by Cost Of Revenue + Gross Profit"
ABSENT = "Total Revenue not reported"
OCF_NOTE = "Operating Cash Flow not reported"


def _with(df, **rows):
    """``df`` plus rows given as ``Cost_Of_Revenue=[...]`` (newest first)."""
    df = df.astype(float)  # a copy; newer pandas refuses floats in an int64 frame
    for name, vals in rows.items():
        df.loc[name.replace("_", " ")] = [float(v) for v in vals]
    return df


def _checked(q_total=None, a_total=None):
    """Frames whose cost + gross profit equal the honest revenue in every period."""
    q_inc, q_cf = _q()
    a_inc, a_cf = _a()
    q_inc = _with(q_inc, Cost_Of_Revenue=[60] * 5, Gross_Profit=[r - 60 for r in REVENUE])
    a_inc = _with(a_inc, Cost_Of_Revenue=[150, 140], Gross_Profit=[250, 210])
    if q_total:
        q_inc = _with(q_inc, Total_Revenue=q_total)
    if a_total:
        a_inc = _with(a_inc, Total_Revenue=a_total)
    return q_inc, a_inc, q_cf, a_cf


def _row(df, label="Total Revenue"):
    return df.loc[label].tolist()


def _company(q_inc, a_inc, q_cf, a_cf):
    q_inc, a_inc, q_cf, a_cf, notes, check = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    c = _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, q_cf=q_cf, a_cf=a_cf, info=USD)
    return c, notes, check


# --- 1. revenue cross-check ------------------------------------------------------
def test_consistent_name_is_left_untouched():
    frames = _checked()
    *out, notes, check = _repair_statements(*frames)
    assert all(a is b for a, b in zip(out, frames))
    assert notes == [] and check == "ok"


def test_one_bad_quarter_like_hon_is_corrected():
    # HON 2025-12: 6,860M became 22,739M, inside the TTM window.
    c, notes, check = _company(*_checked(q_total=[130, 120, 115, 365, 100]))
    assert c.basis == "TTM" and c.revenue_ttm == 475
    assert check == "corrected" and len(notes) == 1 and notes[0].startswith(CORRECTED)
    assert "2025-12-31" in notes[0]


def test_definition_change_like_mo_uses_the_sum_in_both_frames():
    # Every period includes excise taxes: levels AND growth come from the old definition.
    q = [r * 1.15 for r in REVENUE]
    c, _, check = _company(*_checked(q_total=q, a_total=[460, 420]))
    assert check == "corrected" and c.revenue_ttm == 475
    assert (c.revenue_fy, c.revenue_fy_prior) == (400, 350)
    assert (c.revenue_latest_q, c.revenue_year_ago_q) == (130, 100)
    assert [p.revenue for p in c.history] == [350, 400]


def test_a_mismatch_in_one_frame_corrects_the_other_too():
    # The quarters agree within 1%, but one annual year does not: no mixed definitions.
    q_total = [r * 1.005 for r in REVENUE]
    q_inc, a_inc, *_, check = _repair_statements(*_checked(q_total=q_total,
                                                           a_total=[460, 350]))
    assert check == "corrected"
    assert _row(q_inc) == REVENUE and _row(a_inc) == [400, 350]


def test_new_fiscal_year_without_cost_rows_is_dropped_on_a_corrected_name():
    # FY2025 only in the new definition (460) vs FY2024 in the old: 31% false growth.
    q_inc, a_inc, q_cf, a_cf = _checked(a_total=[460, 402])
    a_inc = _with(a_inc, Cost_Of_Revenue=[NAN, 140], Gross_Profit=[NAN, 210])
    _, fixed, *_ = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    assert pd.isna(fixed.loc["Total Revenue"].iloc[0])
    assert fixed.loc["Total Revenue"].iloc[1] == 350


def test_new_fiscal_year_without_cost_rows_is_kept_on_a_consistent_name():
    q_inc, a_inc, q_cf, a_cf = _checked()
    a_inc = _with(a_inc, Cost_Of_Revenue=[NAN, 140], Gross_Profit=[NAN, 210])
    _, same, *_, check = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    assert _row(same) == [400, 350] and check == "ok"


def test_a_corrected_name_never_falls_back_to_operating_revenue():
    # The annual frame has no cost rows at all: unknown, not another definition.
    q_inc, a_inc, q_cf, a_cf = _checked(q_total=[130, 120, 115, 365, 100])
    a_inc = _with(a_inc.drop(index=["Cost Of Revenue", "Gross Profit"]),
                  Operating_Revenue=[460, 402])
    _, fixed, *_ = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    assert fixed.loc["Total Revenue"].isna().all()
    with pytest.raises(DataUnavailable, match="annual revenue history too short"):
        _company(q_inc, a_inc, None, a_cf)


def test_absent_total_revenue_row_uses_the_sum_before_operating_revenue():
    q_inc, a_inc, q_cf, a_cf = _checked()
    a_inc = _with(a_inc.drop(index="Total Revenue"), Operating_Revenue=[390, 300])
    q, a, *_, notes, check = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    assert _row(a) == [400, 350] and q is q_inc and check == "corrected"
    assert notes == [f"annual {ABSENT} - Cost Of Revenue + Gross Profit used"]


def test_a_name_without_both_rows_keeps_total_revenue():
    q_inc, q_cf = _q()
    a_inc, a_cf = _a()
    a_inc = _with(a_inc, Gross_Profit=[1, 1])  # one row of the pair proves nothing
    q, a, *_, notes, check = _repair_statements(q_inc, a_inc, q_cf, a_cf)
    assert q is q_inc and a is a_inc and notes == [] and check == "not checked"


@pytest.mark.parametrize("total, check", [(131.2, "ok"), (131.4, "corrected")])
def test_one_percent_tolerance(total, check):
    assert _repair_statements(*_checked(q_total=[total, *REVENUE[1:]]))[-1] == check


def test_missing_frames_are_tolerated():
    assert _repair_statements(None, None, None, None) == (
        None, None, None, None, [], "not checked")


# --- 2. fiscal years with both revenue and operating cash flow ---------------------
def _annual3(rev, ocf):
    dates = ["2025-12-31", "2024-12-31", "2023-12-31"]
    a_inc = _frame({"Total Revenue": rev, "Diluted Average Shares": [10, 11, 12],
                    "Net Income": [70, 55, 40], "Operating Income": [90, 80, 70]}, dates)
    a_cf = _frame({"Operating Cash Flow": ocf, "Capital Expenditure": [-18, -15, -12],
                   "Stock Based Compensation": [9, 8, 7]}, dates)
    return a_inc, a_cf


def test_annual_basis_skips_a_year_without_cash_flow():
    # The new codes publish a fiscal year before Yahoo's cash-flow rows do.
    a_inc, a_cf = _annual3([500, 400, 350], [NAN, 118, 100])
    c = _extract_yf("TST", q_inc=None, a_inc=a_inc, q_cf=None, a_cf=a_cf, info=USD)
    assert (c.revenue_ttm, c.revenue_ttm_prior, c.ocf_ttm) == (400, 350, 118)
    # Every other annual line follows the same year.
    assert (c.capex_ttm, c.sbc_ttm, c.net_income_ttm, c.operating_income) == (15, 8, 55, 80)
    assert (c.diluted_shares_now, c.diluted_shares_prior) == (11, 12)
    assert any("FY 2025-12-31 not used" in n for n in c.low_confidence)


def test_annual_basis_skips_a_year_without_revenue():
    a_inc, a_cf = _annual3([NAN, 400, 350], [130, 118, 100])  # the COST case, reversed
    c = _extract_yf("TST", q_inc=None, a_inc=a_inc, q_cf=None, a_cf=a_cf, info=USD)
    assert (c.revenue_ttm, c.ocf_ttm) == (400, 118)


def test_history_still_stops_at_a_missing_middle_year():
    # Cutting the frames to matched years must not splice FY2025 onto FY2023.
    a_inc, a_cf = _annual3([500, 400, 350], [130, NAN, 100])
    q_inc, q_cf = _q()
    c = _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, q_cf=q_cf, a_cf=a_cf, info=USD)
    assert [p.revenue for p in c.history] == [500]
    with pytest.raises(DataUnavailable, match="730|731"):
        _extract_yf("TST", q_inc=None, a_inc=a_inc, q_cf=None, a_cf=a_cf, info=USD)


def test_too_few_matched_years_is_a_precise_skip():
    a_inc, a_cf = _annual3([500, 400, 350], [NAN, NAN, 100])
    with pytest.raises(DataUnavailable, match="revenue and operating cash flow"):
        _extract_yf("TST", q_inc=None, a_inc=a_inc, q_cf=None, a_cf=a_cf, info=USD)


# --- 3. absent Operating Cash Flow row ---------------------------------------------
def test_absent_ocf_row_is_free_cash_flow_minus_capex():
    q_inc, a_inc, q_cf, a_cf = _checked()
    a_cf = _with(a_cf.drop(index="Operating Cash Flow"), Free_Cash_Flow=[100, 85],
                 Cash_Flow_From_Continuing_Operating_Activities=[999, 999])
    c, notes, _ = _company(q_inc, a_inc, q_cf, a_cf)
    assert [p.ocf for p in c.history] == [100, 118]
    assert notes == [f"annual {OCF_NOTE} - Free Cash Flow minus Capital Expenditure used"]


@pytest.mark.parametrize("drop", ["Free Cash Flow", "Capital Expenditure"])
def test_absent_ocf_row_without_both_inputs_keeps_todays_behavior(drop):
    *_, a_cf = _checked()
    a_cf = _with(a_cf.drop(index="Operating Cash Flow"), Free_Cash_Flow=[100, 85],
                 Cash_Flow_From_Continuing_Operating_Activities=[118, 100]).drop(index=drop)
    out = _repair_statements(None, None, None, a_cf)
    assert out[3] is a_cf and out[4] == []


def test_a_reported_ocf_row_with_a_gap_is_not_derived():
    *_, a_cf = _checked()
    a_cf = _with(a_cf, Operating_Cash_Flow=[NAN, 100], Free_Cash_Flow=[100, 85])
    assert _repair_statements(None, None, None, a_cf)[3] is a_cf


# --- the provider applies it once, before the SEC fill and extraction ----------------
def test_provider_repairs_before_the_sec_fill(monkeypatch):
    q_inc, a_inc, q_cf, a_cf = _checked(q_total=[r * 1.15 for r in REVENUE],
                                        a_total=[460, 420])
    # A corrected quarter without cost rows is a gap: SEC fills it, and its concept check
    # compares with the corrected row (against the +15% one it would refuse).
    q_inc = _with(q_inc, Cost_Of_Revenue=[60, NAN, 60, 60, 60])
    bal = _frame({"Cash And Cash Equivalents": [10], "Total Assets": [500],
                  "Stockholders Equity": [300], "Total Debt": [5], "Goodwill": [1]},
                 QUARTERS[:1])

    class Ticker:
        quarterly_income_stmt, income_stmt = q_inc, a_inc
        quarterly_cashflow, cashflow = q_cf, a_cf
        quarterly_balance_sheet = balance_sheet = bal
        info = {**USD, "regularMarketTime": time.time()}  # still trading (#91)

        def __init__(self, *_):
            pass

    monkeypatch.setattr("yfinance.Ticker", Ticker)
    c = YFinanceProvider(sec_client=FakeSec(_facts(Revenues=REV_FACTS)))._fetch_uncached("T")
    assert c.basis == "TTM" and c.revenue_ttm == 475
    assert c.revenue_check == "corrected"
    assert any(n.startswith(CORRECTED) for n in c.low_confidence)
    assert "Q 2026-06-30 revenue from SEC 10-Q" in c.low_confidence


def test_revenue_check_survives_the_cache_and_defaults_to_unknown():
    assert "revenue_check" in _COMPANY_FIELDS
    assert Company.__dataclass_fields__["revenue_check"].default is None


# --- review follow-ups ---------------------------------------------------------------
def test_sbc_gap_does_not_go_annual_when_the_matched_years_cannot_carry_the_name():
    # No quarterly SBC row would move the name to annual (#58), but FY2024 has no cash
    # flow: FY2025 / FY2023 is no growth pair. TTM stays, and its SBC gap is the skip (#90).
    a_inc, a_cf = _annual3([500, 400, 350], [130, NAN, 100])
    q_inc, q_cf = _q()
    with pytest.raises(DataUnavailable, match="recently reported SBC missing"):
        _extract_yf("TST", q_inc=q_inc, a_inc=a_inc, a_cf=a_cf, info=USD,
                    q_cf=q_cf.drop(index="Stock Based Compensation"))


def test_the_correction_note_names_dropped_periods():
    q_inc, a_inc, q_cf, a_cf = _checked(q_total=[r * 1.15 for r in REVENUE])
    q_inc = _with(q_inc, Cost_Of_Revenue=[NAN, 60, 60, 60, 60])
    notes = _repair_statements(q_inc, a_inc, q_cf, a_cf)[4]
    assert notes[0].endswith("; dropped, no such rows: quarterly 2026-09-30")
