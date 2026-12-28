"""NOT_APPLICABLE: balance-sheet financials are set aside before any metric math (#9, D2).

The golden list uses the Yahoo industries and the assets / revenue ratios of the
2026-11-23 snapshot. The four filters would pass every fixture here, so a covered name
that is not caught shows up as a PASS.
"""

from datetime import date
from math import isnan, nan

import pandas as pd
import pytest

from etf_screen import cli
from etf_screen.cache import DiskCache
from etf_screen.export import build_rows
from etf_screen.overrides import apply_override
from etf_screen.providers import DataProvider, DataUnavailable, _extract_yf
from etf_screen.screen import (
    LENDER_ASSETS_TO_REVENUE_MIN,
    FINANCIAL_SECTOR_NOTE,
    ScreenStatus,
    annotate_sector_context,
    evaluate,
    rank,
    sector_medians,
)
from test_screen import make

FIN = "Financial Services"
NOT_CHECKED = "applicability not checked: "


def fin(ticker, industry, ratio=2.0, sector=FIN, rev=30000, **kw):
    """A would-be Track A PASS with the given labels and total assets / revenue."""
    c = make(ticker, rev, 24000, 12000, 1500, 1500, 1000, 1010, 270000, 28, 22,
             net_income=6000, total_assets=ratio * 30000)
    c.sector, c.industry = sector, industry
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def notes(r):
    return [n for n in r.low_confidence_notes if n.startswith(NOT_CHECKED)]


# --- golden list -------------------------------------------------------------
@pytest.mark.parametrize("ticker, industry, ratio", [
    ("COF", "Credit Services", 10.7), ("SYF", "Credit Services", 8.1),
    ("AXP", "Credit Services", 4.0), ("JPM", "Banks - Diversified", 25.6),
    ("KEY", "Banks - Regional", 24.9), ("AMP", "Asset Management", 9.7),
    ("BX", "Asset Management", 3.6), ("IBKR", "Capital Markets", 21.1),
    ("PGR", "Insurance - Property & Casualty", 1.4), ("PRU", "Insurance - Life", 12.6),
    ("BRK-B", "Insurance - Diversified", 3.0), ("EG", "Insurance - Reinsurance", 3.8),
    ("VOYA", "Financial Conglomerates", 22.2),
])
def test_balance_sheet_financials_are_not_applicable(ticker, industry, ratio):
    r = evaluate(fin(ticker, industry, ratio))
    assert r.status is ScreenStatus.NOT_APPLICABLE and r.not_applicable
    assert not r.passed and not r.evaluable and not r.watchlist and not r.needs_data
    assert r.track == "—" and isnan(r.rule40) and industry in r.reasons[0]
    assert r.financial_sector_note is None and notes(r) == []


@pytest.mark.parametrize("ticker, industry, ratio", [
    ("V", "Credit Services", 2.1), ("MA", "Credit Services", 1.6),
    ("PYPL", "Credit Services", 2.4),
    ("CME", "Financial Data & Stock Exchanges", 27.6),
    ("CBOE", "Financial Data & Stock Exchanges", 2.1),
    ("COIN", "Financial Data & Stock Exchanges", 4.9),
    ("AON", "Insurance Brokers", 3.7), ("VYLR", "Shell Companies", 5.1),
])
def test_fee_based_financials_stay_evaluable(ticker, industry, ratio):
    r = evaluate(fin(ticker, industry, ratio))
    assert r.status is ScreenStatus.PASS and r.evaluable and not r.not_applicable
    assert r.financial_sector_note == FINANCIAL_SECTOR_NOTE
    assert notes(r) == []


def test_credit_services_cutoff_is_inclusive():
    assert LENDER_ASSETS_TO_REVENUE_MIN == 3.0
    assert evaluate(fin("AT", "Credit Services", 3.0)).not_applicable
    assert evaluate(fin("UNDER", "Credit Services", 2.99)).passed


@pytest.mark.parametrize("industry, covered", [
    ("Banks—Regional", True), ("Insurance–Life", True),            # old Yahoo dashes
    ("Financial - Capital Markets", True),                          # FMP spellings
    ("Financial - Credit Services", True), ("Financial - Conglomerates", True),
    ("Financial - Data & Stock Exchanges", False), ("Insurance - Brokers", False),
])
def test_label_spellings(industry, covered):
    r = evaluate(fin("X", industry, 10.0))
    assert r.not_applicable is covered and notes(r) == []


def test_other_sectors_are_untouched_whatever_the_ratio():
    r = evaluate(fin("MSTR", "Software - Application", 155.8, sector="Technology"))
    assert r.passed and notes(r) == [] and r.financial_sector_note is None


# --- precedence --------------------------------------------------------------
def test_pre_revenue_firewall_wins():
    r = evaluate(fin("BANK", "Banks - Regional", rev=0))
    assert r.status is ScreenStatus.PRE_REVENUE and notes(r) == []


def test_beats_recent_ipo_and_every_gate_outcome():
    today = date(2026, 12, 28)
    c = fin("NEWB", "Banks - Regional", 20, ipo_date="2026-11-01")
    assert evaluate(c, today=today).not_applicable
    # 0 of 3 years of history would be INSUFFICIENT_HISTORY; no estimates, NEEDS_DATA.
    assert evaluate(fin("B", "Banks - Regional", 20), consistency_years=3).not_applicable
    assert evaluate(fin("B", "Banks - Regional", 20, forward_pe=None)).not_applicable


def test_never_ranked_and_never_a_sector_peer():
    banks = [evaluate(fin(f"B{i}", "Banks - Regional", 20)) for i in range(6)]
    v = evaluate(fin("V", "Credit Services", 2.1))
    assert sector_medians(banks + [v]) == {}
    annotate_sector_context(banks + [v])
    for mode in ("rule40", "sector-relative"):
        assert rank(banks + [v], mode=mode) == [v]


# --- a missing label is visible, never a silent PASS ---------------------------
@pytest.mark.parametrize("kw, cause", [
    (dict(industry=""), "industry not reported"),
    (dict(industry="Credit Services", sector="Unknown"), "sector not reported"),
    (dict(industry="", sector="Unknown"), "sector and industry not reported"),
    (dict(industry="Digital Asset Treasuries"), "Digital Asset Treasuries"),
    (dict(industry="Credit Services", total_assets=nan), "ratio"),
    (dict(industry="Credit Services", total_assets=0), "ratio"),
])
def test_unchecked_name_is_evaluated_and_says_so(kw, cause):
    r = evaluate(fin("COF", kw.pop("industry"), 10.7, **kw))
    assert not r.not_applicable
    assert len(notes(r)) == 1 and cause in notes(r)[0]
    assert r.financial_sector_note is None  # "screened as fee-based" would be a guess
    row = build_rows([r], [], {})[0]
    assert NOT_CHECKED in row["low_confidence"] and NOT_CHECKED in cli._flags(r)


def test_cof_without_an_industry_still_passes_with_the_note():
    assert evaluate(fin("COF", "", 10.7)).passed


# --- provider: capex is unknown, not a skip, for covered names only -------------
def _frame(rows, periods):
    return pd.DataFrame(rows, index=pd.to_datetime(periods)).T


def _statements(assets):
    years = ["2025-12-31", "2024-12-31", "2023-12-31"]
    inc = _frame({"Total Revenue": [180e9, 170e9, 155e9], "Net Income": [58e9, 57e9, 49e9],
                  "Diluted Average Shares": [2.8e9, 2.9e9, 2.95e9]}, years)
    cf = _frame({"Operating Cash Flow": [-40e9, 12e9, 13e9]}, years)  # no capex row
    bal = _frame({"Cash And Cash Equivalents": [400e9], "Total Assets": [assets],
                  "Stockholders Equity": [350e9], "Total Debt": [450e9]}, years[:1])
    return inc, cf, bal


def _yf(ticker, sector, industry, assets=4.4e12):
    inc, cf, bal = _statements(assets)
    return _extract_yf(ticker, None, inc, None, cf,
                       {"marketCap": 8e11, "sector": sector, "industry": industry},
                       a_bal=bal)


class _Yf(DataProvider):
    """The real extraction behind the real fetch / cache path, without a network."""

    name = "yf-test"
    labels = {"JPM": (FIN, "Banks - Diversified"), "SYF": (FIN, "Credit Services"),
              "O": ("Real Estate", "REIT - Retail"),
              "VEEV": ("Healthcare", "Health Information Services"),
              "NOLABEL": (None, None), "NETWORK": (FIN, "Credit Services")}

    def _fetch_uncached(self, ticker):
        assets = 3e11 if ticker == "NETWORK" else 4.4e12  # NETWORK: ratio 1.7
        return _yf(ticker, *self.labels[ticker], assets=assets)


@pytest.mark.parametrize("ticker", ["JPM", "SYF"])
def test_covered_name_without_capex_is_not_applicable_not_skipped(ticker):
    c = _Yf().fetch(ticker)
    assert isnan(c.capex_ttm)  # unknown, never 0
    assert any("capex not reported" in n for n in c.low_confidence)
    r = cli._screen_one(_Yf(), ticker, None)
    assert r.status is ScreenStatus.NOT_APPLICABLE


@pytest.mark.parametrize("ticker", ["O", "VEEV", "NOLABEL", "NETWORK"])
def test_other_names_without_capex_still_skip(ticker):
    with pytest.raises(DataUnavailable, match="annual capex unavailable from yfinance"):
        _Yf().fetch(ticker)
    assert isinstance(cli._screen_one(_Yf(), ticker, None), cli.Skipped)


def test_unknown_capex_survives_the_cache(tmp_path, monkeypatch):
    monkeypatch.setattr("etf_screen.cache.CACHE_ROOT", tmp_path)
    _Yf(cache=DiskCache("yf-test")).fetch("JPM")
    monkeypatch.setattr(_Yf, "_fetch_uncached", None)  # the second read is a cache hit
    c = _Yf(cache=DiskCache("yf-test")).fetch("JPM")
    assert isnan(c.capex_ttm) and evaluate(c).not_applicable


def test_unknown_capex_can_never_pass():
    # An override that moves a lender under the cutoff meets the NaN guard, not a PASS.
    c = apply_override(_Yf().fetch("SYF"), {"total_assets": 1e11})
    assert evaluate(c).status is ScreenStatus.NOT_EVALUABLE


# --- report and export ---------------------------------------------------------
class _Canned(DataProvider):
    name = "mock"
    DATA = {c.ticker: c for c in (
        fin("V", "Credit Services", 2.1),
        fin("COF", "Credit Services", 10.7, sbc_assumed_zero=True,
            goodwill_assumed_zero=True),
        fin("NEWCO", "", ipo_date=date.today().isoformat()))}

    def _fetch_uncached(self, ticker):
        return self.DATA[ticker]


def test_report_section_and_export(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(cli.PROVIDERS, "mock", _Canned)
    out = tmp_path / "x.csv"
    assert cli.run(cli.build_parser().parse_args(
        ["--provider", "mock", "--tickers", "V,COF,NEWCO", "--no-cache",
         "--consistency-years", "0", "--export", "csv", "--out", str(out)])) == 0
    text = capsys.readouterr().out
    assert "not applicable  : 1" in text and "evaluated       : 2" in text
    section = text.split("NOT_APPLICABLE (1)")[1].split("\n\n")[0]
    assert "COF" in section and "Credit Services, total assets 10.7x revenue" in section
    # Its unread assumed-zero lines are not up for review, and it is not "rejected".
    assert "SBC assumed 0 (" not in text and "line assumed 0 (" not in text
    assert "rejected        : 0" in text
    # A set-aside name shows the missing label too.
    assert NOT_CHECKED in text.split("RECENT_IPO (1)")[1]
    row = next(ln for ln in out.read_text().splitlines() if ln.startswith("COF,"))
    assert "NOT_APPLICABLE" in row and "balance-sheet financial" in row
