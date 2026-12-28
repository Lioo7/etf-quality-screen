"""Tests for the RECENT_IPO classification (Feature 6, v0.2).

A name whose first trading date falls inside the seasoning window (default 12
months) is set aside as RECENT_IPO — never in the shortlist, reported in its
own section like INSUFFICIENT_HISTORY. An unknown IPO date is flagged and the
name is screened normally: never guessed, never silently excluded. A date the
price history contradicts is unknown too (#91, D30).
"""

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from etf_screen.screen import ScreenStatus, _ipo_is_recent, _months_before, evaluate
from test_screen import make

TODAY = date(2026, 7, 8)


def _passing(ipo_date=None):
    """A clean Track-A snapshot; `ipo_date` drives the seasoning check."""
    c = make("IPO", 1000, 700, 400, 50, 50, 1000, 1000, 5000, 30, 20, net_income=200)
    c.ipo_date = ipo_date
    return c


# --- pure helpers -------------------------------------------------------------
def test_months_before_regular():
    assert _months_before(date(2026, 7, 8), 12) == date(2025, 7, 8)
    assert _months_before(date(2026, 7, 8), 6) == date(2026, 1, 8)


def test_months_before_clamps_month_end():
    # 12 months before Feb-29 of a leap year -> Feb-28.
    assert _months_before(date(2028, 2, 29), 12) == date(2027, 2, 28)
    # 3 months before May-31 -> Feb-28 (2026 not a leap year).
    assert _months_before(date(2026, 5, 31), 3) == date(2026, 2, 28)


def test_ipo_is_recent_boundaries():
    assert _ipo_is_recent("2026-03-01", 12, TODAY)          # 4 months ago
    assert not _ipo_is_recent("2020-01-15", 12, TODAY)      # seasoned
    assert not _ipo_is_recent("2025-07-08", 12, TODAY)      # exactly 12 mo -> seasoned
    assert _ipo_is_recent("2025-07-09", 12, TODAY)          # one day inside


def test_unknown_or_bad_dates_are_never_recent():
    assert not _ipo_is_recent(None, 12, TODAY)
    assert not _ipo_is_recent("not-a-date", 12, TODAY)
    assert not _ipo_is_recent("", 12, TODAY)


def test_zero_months_disables_the_check():
    assert not _ipo_is_recent("2026-07-01", 0, TODAY)


def test_yf_first_trade_date_handles_both_field_variants():
    # yfinance shipped the field as firstTradeDateEpochUtc (seconds), then as
    # firstTradeDateMilliseconds (~2026) -- each converted per its own unit,
    # never guessed from magnitude. Absent/junk -> None (the never-guess rule).
    from etf_screen.providers import _yf_first_trade_date
    assert _yf_first_trade_date({"firstTradeDateEpochUtc": 511056000}) == "1986-03-13"
    assert _yf_first_trade_date(
        {"firstTradeDateMilliseconds": 511056000000}) == "1986-03-13"
    # Seconds field wins when both are present (it needs no unit conversion).
    assert _yf_first_trade_date(
        {"firstTradeDateEpochUtc": 511056000,
         "firstTradeDateMilliseconds": 999}) == "1986-03-13"
    assert _yf_first_trade_date({}) is None
    assert _yf_first_trade_date({"firstTradeDateMilliseconds": "junk"}) is None
    assert _yf_first_trade_date({"firstTradeDateEpochUtc": 0}) is None


# --- the listing date against the price history (#91, D30) ----------------------
def _listed(claim, first_bar, **info):
    """The Company for a source listing date and the first bar of its price history
    (None: the price request failed)."""
    from etf_screen.providers import _extract_yf
    from test_replay_diff import _frames, _info
    ms = datetime.fromisoformat(f"{claim}T13:30:00").replace(
        tzinfo=timezone.utc).timestamp() * 1000 if claim else None
    closes = None
    if first_bar:
        days = pd.bdate_range(first_bar, "2026-12-28", tz="America/New_York")
        closes = pd.Series([100.0] * len(days), index=days)
    f = _frames()
    return _extract_yf("TST", q_inc=f["q_inc"], a_inc=f["a_inc"], q_cf=f["q_cf"],
                       a_cf=f["a_cf"], q_bal=f["q_bal"], closes=closes,
                       info=_info(firstTradeDateMilliseconds=ms, **info))


RUN = date(2026, 12, 28)


def _date_notes(c):
    return [n for n in c.low_confidence if "first trading date" in n]


def test_a_live_company_with_a_wrong_recent_date_is_not_a_recent_ipo():
    c = _listed("2026-07-17", "1991-06-26")
    assert c.ipo_date is None  # unknown: the first bar is never used as the date
    assert _date_notes(c) == [
        "first trading date contradicted: source says 2026-07-17, price history starts "
        "1991-06-26 - treated as unknown, IPO seasoning not checked"]
    r = evaluate(c, today=RUN)
    assert r.ipo_date_unknown and r.status is not ScreenStatus.RECENT_IPO


@pytest.mark.parametrize("claim", ["2026-06-12",    # SPCX, an IPO
                                   "2026-06-15"])   # HONA, a spin-off
def test_true_recent_listings_stay_recent_ipo(claim):
    for first_bar in (claim, None):  # a failed price request contradicts nothing
        c = _listed(claim, first_bar)
        assert c.ipo_date == claim and _date_notes(c) == []
        assert evaluate(c, today=RUN).status is ScreenStatus.RECENT_IPO


def test_a_seasoned_spin_off_is_screened_normally():
    c = _listed("2025-02-13", "2025-02-13", lastSplitDate=1_795_132_800)  # SNDK
    assert c.ipo_date == "2025-02-13" and _date_notes(c) == []
    r = evaluate(c, today=RUN)
    assert not r.recent_ipo and not r.ipo_date_unknown


@pytest.mark.parametrize("first_bar, kept", [
    ("2026-06-05", True), ("2026-06-04", False),    # 10 and 11 days before the date
    ("2026-06-25", True), ("2026-06-26", False)])   # 10 and 11 days after it
def test_listing_date_tolerance_is_ten_days_either_way(first_bar, kept):
    assert _listed("2026-06-15", first_bar).ipo_date == ("2026-06-15" if kept else None)


def test_a_missing_listing_date_keeps_the_plain_note():
    c = _listed(None, "1991-06-26")
    assert c.ipo_date is None
    assert _date_notes(c) == ["first trading date unknown - IPO seasoning not checked"]


# --- integration with evaluate() ----------------------------------------------
def test_recent_ipo_overrides_a_would_be_pass():
    c = _passing(ipo_date="2026-03-01")
    assert evaluate(c, today=TODAY, ipo_seasoning_months=0).passed  # sanity
    r = evaluate(c, today=TODAY)
    assert r.status is ScreenStatus.RECENT_IPO and r.recent_ipo
    assert not r.passed and r.track == "—"
    assert any("recent IPO" in reason for reason in r.reasons)


def test_recent_ipo_overrides_a_would_be_rejection_too():
    # Even a snapshot-failing name is classified RECENT_IPO, not REJECTED —
    # judging an unseasoned listing on distorted inputs is false confidence.
    c = make("BADIPO", 20000, 16000, 7000, 1000, 1200, 1500, 1510, 200000, 60, 12,
             net_income=4000)
    c.ipo_date = "2026-05-01"
    r = evaluate(c, today=TODAY)
    assert r.status is ScreenStatus.RECENT_IPO


def test_seasoned_listing_screens_normally():
    r = evaluate(_passing(ipo_date="2019-06-01"), today=TODAY)
    assert r.passed and not r.recent_ipo and not r.ipo_date_unknown


def test_unknown_ipo_date_screens_normally_and_is_flagged():
    r = evaluate(_passing(ipo_date=None), today=TODAY)
    assert r.passed
    assert r.ipo_date_unknown


def test_recent_ipo_sheds_watchlist_unlock_prices():
    # A would-be-WATCHLIST name that is also inside the seasoning window is
    # RECENT_IPO with NO unlock prices — buy triggers are WATCHLIST-only and
    # an unseasoned listing has no actionable trigger.
    from test_watchlist import _wonderful_but_pricey
    c = _wonderful_but_pricey()
    assert evaluate(c, today=TODAY).watchlist  # sanity: watchlist without the IPO
    c.ipo_date = "2026-03-01"
    r = evaluate(c, today=TODAY)
    assert r.status is ScreenStatus.RECENT_IPO
    assert r.unlock_ps_price is None and r.unlock_peg_price is None


def test_pre_revenue_firewall_still_wins():
    # The firewall runs FIRST: a pre-revenue recent listing stays PRE_REVENUE.
    c = make("PRE", 0, 0, 0, 0, 0, 100, 100, 5000, None, 0, net_income=-50)
    c.ipo_date = "2026-05-01"
    r = evaluate(c, today=TODAY)
    assert r.status is ScreenStatus.PRE_REVENUE


def test_seasoning_window_is_configurable():
    c = _passing(ipo_date="2026-01-08")  # 6 months ago
    assert evaluate(c, today=TODAY, ipo_seasoning_months=12).recent_ipo
    assert evaluate(c, today=TODAY, ipo_seasoning_months=6).passed


def test_mock_fresh_ticker_is_recent_ipo():
    from etf_screen.providers import MockProvider
    c = MockProvider().fetch("FRESH")
    r = evaluate(c)  # real today: mock date is dynamic, always ~4 months back
    assert r.status is ScreenStatus.RECENT_IPO
