"""A stock that no longer trades is "could not source", never screened (#91, D30).

Yahoo keeps serving a delisted company's statements and its last quote, so the name would
be judged on a frozen price nobody can buy at. ``YFinanceProvider`` takes the newest sign
of trading, the quote time or the last price bar, and skips the name when it is more than
10 days before the run. One of the two may be missing (one failed Yahoo request).
"""

from datetime import date, datetime, timezone

import pandas as pd
import pytest

from etf_screen import cli
from etf_screen.health import _skip_cause
from etf_screen.providers import DataUnavailable, YFinanceProvider
from etf_screen.screen import ScreenStatus, evaluate
from test_replay_diff import _frames, _info

TODAY = date(2026, 12, 28)


def _epoch(day: str) -> int:
    """21:00 UTC, the New York close."""
    return int(datetime.fromisoformat(f"{day}T21:00:00").replace(
        tzinfo=timezone.utc).timestamp())


def _bars(*days, value=15.04):
    return pd.Series([value] * len(days),
                     index=pd.DatetimeIndex(pd.to_datetime(list(days))).tz_localize(
                         "America/New_York"))


@pytest.fixture
def fetch(monkeypatch):
    """``fetch(bars, **info)`` through the provider's real fetch path; ``bars=None`` is a
    failed price-history request."""
    class AnyDate(type):  # the provider tests its column labels with isinstance(c, date)
        def __instancecheck__(cls, obj):
            return isinstance(obj, date)

    class Pinned(date, metaclass=AnyDate):
        @classmethod
        def today(cls):
            return cls(TODAY.year, TODAY.month, TODAY.day)

    def run(bars, screen_one=False, **info):
        frames = _frames()

        class Ticker:
            quarterly_income_stmt, income_stmt = frames["q_inc"], frames["a_inc"]
            quarterly_cashflow, cashflow = frames["q_cf"], frames["a_cf"]
            quarterly_balance_sheet, balance_sheet = frames["q_bal"], None

            def __init__(self, *_):
                self.info = _info(**{"regularMarketTime": None, **info})

            def history(self, **_):
                if bars is None:
                    raise RuntimeError("Yahoo price request failed")
                return pd.DataFrame({"Close": bars})

        monkeypatch.setattr("yfinance.Ticker", Ticker)
        monkeypatch.setattr("etf_screen.providers.date", Pinned)
        provider = YFinanceProvider(cache=None, fetch_timeout=0)
        return cli._screen_one(provider, "TST", None) if screen_one else provider.fetch("TST")

    return run


# --- no longer trading -> could not source ----------------------------------------------
@pytest.mark.parametrize("last", ["2026-12-04", "2026-10-30"])  # AES, KVUE
def test_one_old_bar_and_no_quote_time_is_could_not_source(fetch, last):
    listed = _epoch("2026-07-17") * 1000  # the date Yahoo gives every delisted name
    with pytest.raises(DataUnavailable) as exc:
        fetch(_bars(last), firstTradeDateMilliseconds=listed)
    assert str(exc.value) == (
        f"TST: no recent price from yfinance (last {last}): may be delisted")


def test_the_cli_reports_a_delisted_name_as_skipped_not_recent_ipo(fetch):
    r = fetch(_bars("2026-12-04"), screen_one=True,
              firstTradeDateMilliseconds=_epoch("2026-07-17") * 1000)
    assert isinstance(r, cli.Skipped) and "may be delisted" in r.reason
    # Data health groups these names whatever their last date.
    assert _skip_cause(r) == "no recent price from yfinance (last DATE): may be delisted"


def test_no_trade_date_at_all_says_so(fetch):
    # Both replay_diff's view of AES (no history, no quote time) and an empty series.
    for bars in (None, _bars()):
        with pytest.raises(DataUnavailable, match=r"no recent price from yfinance "
                                                  r"\(no trade date\): may be delisted"):
            fetch(bars)


def test_an_empty_last_bar_is_not_a_trade(fetch):
    bars = _bars("2026-12-04", "2026-12-28")
    bars.iloc[-1] = float("nan")
    with pytest.raises(DataUnavailable, match="last 2026-12-04"):
        fetch(bars)


def test_an_old_quote_time_does_not_hide_behind_a_missing_history(fetch):
    with pytest.raises(DataUnavailable, match="last 2026-12-04"):
        fetch(None, regularMarketTime=_epoch("2026-12-04"))


def test_a_not_applicable_name_that_stopped_trading_is_skipped_too(fetch):
    bank = {"sector": "Financial Services", "industry": "Banks - Regional"}
    assert evaluate(fetch(_bars("2026-12-28"), **bank)).status is ScreenStatus.NOT_APPLICABLE
    with pytest.raises(DataUnavailable, match="may be delisted"):
        fetch(_bars("2026-12-04"), **bank)


# --- still trading -> screened ----------------------------------------------------------
def test_a_missing_quote_time_with_a_recent_bar_is_screened(fetch):
    assert fetch(_bars("2000-01-01", "2026-12-24")).ipo_date == "2000-01-01"


def test_a_failed_price_history_with_a_recent_quote_time_is_screened(fetch):
    c = fetch(None, regularMarketTime=_epoch("2026-12-24"))
    assert c.revenue_ttm == 475
    assert any("price history unavailable" in n for n in c.low_confidence)


def test_the_newest_of_the_two_dates_counts(fetch):
    fetch(_bars("2000-01-01", "2026-12-04"), regularMarketTime=_epoch("2026-12-24"))
    fetch(_bars("2000-01-01", "2026-12-24"), regularMarketTime=_epoch("2026-12-04"))


def test_a_junk_quote_time_is_ignored(fetch):
    fetch(_bars("2000-01-01", "2026-12-24"), regularMarketTime="junk")


@pytest.mark.parametrize("last, trades", [
    ("2026-12-23", True),    # long weekend plus a holiday
    ("2026-12-18", True),    # exactly 10 days
    ("2026-12-17", False),   # 11 days
])
def test_ten_day_boundary(fetch, last, trades):
    for bars, info in ((_bars("2000-01-01", last), {}),
                       (None, {"regularMarketTime": _epoch(last)})):
        if trades:
            fetch(bars, **info)
        else:
            with pytest.raises(DataUnavailable, match=f"last {last}"):
                fetch(bars, **info)
