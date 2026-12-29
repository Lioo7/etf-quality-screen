"""Tests for the informational CYCLICAL flag and the concentration line (#15, D3).

The flag reads gross-margin swings over the newest 3 fiscal years. It is advisory: the
regression test at the bottom proves verdicts, tracks, reasons and rank are identical
whatever it says.
"""

from dataclasses import replace
from math import inf, nextafter

import pytest

from etf_screen import cli, screen
from etf_screen.export import COLUMNS, Provenance, build_rows, export
from etf_screen.providers import MockProvider
from etf_screen.screen import (
    AnnualPeriod, ScreenStatus, cyclical_note, evaluate, margin_profile, rank,
)
from test_screen import ACCEPTANCE, make

# Gross margin % by fiscal year, from the 2026-12-28 snapshot.
SNDK = [7.1, 16.1, 30.1, 71.5]
STX = [18.3, 23.4, 35.2, 45.6]
APP = [55.4, 80.6, 83.9, 87.9]
LRCX = [44.6, 47.3, 48.7, 50.5]


def _history(margins, net_income=None, last=2026):
    ni = net_income or [None] * len(margins)
    first = last - len(margins) + 1
    return [AnnualPeriod(str(first + i), 1000, 400, 50, 50, net_income=n,
                         cogs=None if gm is None else 1000 * (1 - gm / 100))
            for i, (gm, n) in enumerate(zip(margins, ni))]


def _profile(margins, net_income=None):
    return margin_profile(_history(margins, net_income))


def _co(ticker, margins, mcap=5000, sector="Technology", industry="Computer Hardware", **kw):
    """A name whose snapshot passes Track A at the default cap, WATCHLIST at 30000."""
    c = make(ticker, 1000, 700, 400, 50, 50, 1000, 1000, mcap, 30, 20, net_income=200, **kw)
    return replace(c, history=_history(margins), sector=sector, industry=industry)


def _watch(ticker, margins, **kw):
    return replace(_co(ticker, margins, mcap=30000, **kw), forward_pe=90.0)


# --- the rule ----------------------------------------------------------------
@pytest.mark.parametrize("margins", [SNDK, STX])
def test_swinging_margins_are_flagged(margins):
    assert _profile(margins).cyclical is True


@pytest.mark.parametrize("margins", [APP, LRCX, [75.0] * 4])
def test_stable_recent_margins_are_not_flagged(margins):
    # APP: only the oldest year (before the discontinued business) differs.
    assert _profile(margins).cyclical is False


def test_flag_stays_on_after_the_peak():
    mp = _profile([30.0, 71.0, 83.0, 60.0])
    assert mp.gm_stddev_3y == pytest.approx(9.4, abs=0.05)
    assert mp.cyclical is True


def test_cutoff_is_five_points_inclusive(monkeypatch):
    assert screen.CYCLICAL_GM_STDDEV_MIN == 5.0
    # stddev of (x-d, x, x+d) is d * sqrt(2/3): 5.0 sits between d = 6.12 and 6.13.
    assert _profile([50 - 6.12, 50, 50 + 6.12]).cyclical is False
    assert _profile([50 - 6.13, 50, 50 + 6.13]).cyclical is True
    # No three rational margins give exactly 5.0, so move the cutoff onto a value.
    exact = _profile(STX).gm_stddev_3y
    monkeypatch.setattr(screen, "CYCLICAL_GM_STDDEV_MIN", exact)
    assert _profile(STX).cyclical is True
    monkeypatch.setattr(screen, "CYCLICAL_GM_STDDEV_MIN", nextafter(exact, inf))
    assert _profile(STX).cyclical is False


@pytest.mark.parametrize("margins", [
    [], [20.0, 60.0],                 # under 3 years
    [None] * 4,                       # no cost of revenue at all
    [7.0, 16.0, None, 71.0],          # a gap inside the newest 3: never bridged
    [7.0, 16.0, 30.0, None],          # newest year missing
])
def test_unknown_is_none_never_false(margins):
    mp = _profile(margins)
    assert mp.cyclical is None and mp.gm_stddev_3y is None
    assert cyclical_note(mp) is None


def test_a_gap_older_than_three_years_does_not_matter():
    assert _profile([None, 16.1, 30.1, 71.5]).cyclical is True


# --- the note ----------------------------------------------------------------
AT_HIGH = ("margin at its highest on record: trailing profits may be near a cycle peak; "
           "P/E, PEG and P/S all look cheapest there")


def test_note_at_the_highest_margin():
    note = cyclical_note(_profile(SNDK))
    assert AT_HIGH in note and "below its high" not in note
    assert "7.1 -> 16.1 -> 30.1 -> 71.5" in note


def test_note_below_the_high():
    note = cyclical_note(_profile([30.0, 71.0, 83.0, 60.0]))
    assert ("margin below its high of 83.0% (FY2025): profits may already be falling, "
            "while trailing figures still look cheap") in note
    assert "highest on record" not in note


def test_note_high_may_predate_the_newest_three_years():
    assert "below its high of 90.0% (FY2023)" in cyclical_note(
        _profile([90.0, 16.0, 30.0, 71.0]))


def test_note_shows_an_older_missing_year():
    # "Highest on record" must not hide that one year's margin is unknown.
    assert "[N/A -> 16.1 -> 30.1 -> 71.5]" in cyclical_note(_profile([None, 16.1, 30.1, 71.5]))
    assert "[7.1 -> N/A -> 16.1 -> 30.1 -> 71.5]" in cyclical_note(
        _profile([7.1, None, 16.1, 30.1, 71.5]))


def test_loss_to_record_profit_is_a_supporting_detail():
    detail = "net loss in FY2024, FY2025, then the highest profit on record in FY2026"
    assert detail in cyclical_note(_profile(SNDK, [5, -10, -20, 60]))
    for ni in ([5, 10, 20, 60],        # no loss year
               [90, -10, -20, 60],     # not a record
               [5, -10, -20, -5],      # still a loss
               [None, -10, -20, 60],   # "record" can't be claimed with a missing year
               [5, -10, -20, None]):
        assert "net loss" not in cyclical_note(_profile(SNDK, ni))


def test_loss_to_record_profit_alone_does_not_flag():
    assert _profile(LRCX, [-10, 5, 10, 60]).cyclical is False


def test_unflagged_name_has_no_note():
    assert cyclical_note(_profile(APP)) is None


# --- report and export -------------------------------------------------------
def _run(monkeypatch, capsys, tmp_path, companies, fmt="md"):
    by = {c.ticker: c for c in companies}
    monkeypatch.setattr(MockProvider, "fetch", lambda self, t: by[t])
    out = tmp_path / f"out.{fmt}"
    args = cli.build_parser().parse_args(
        ["--provider", "mock", "--tickers", ",".join(by), "--consistency-years", "0",
         "--export", fmt, "--out", str(out)])
    assert cli.run(args) == 0
    return capsys.readouterr().out, out.read_text()


def test_report_section_and_header_lines_present(monkeypatch, capsys, tmp_path):
    console, saved = _run(monkeypatch, capsys, tmp_path, [
        _co("SNDK", SNDK), _co("STX", STX), _co("LRCX", LRCX, industry="Semis"),
        _watch("WTCH", [30.0, 71.0, 83.0, 60.0])])
    section = console.split("\nCYCLICAL (3)")[1].split("\n\n")[0]
    assert "SNDK" in section and "STX" in section and "WTCH" in section
    assert "WATCHLIST" in section and "below its high of 83.0% (FY2025)" in section
    assert "\n  LRCX" not in section
    assert "Not flagged doesn't mean not cyclical" in section
    assert "CYCLICAL" in console.split("Why survivors passed:")[1].split("LRCX")[0]

    conc = "Technology 3 of 3; shared industries: Computer Hardware 2 (SNDK, STX)"
    assert f"concentration (PASS names): {conc}" in console
    assert f"- **concentration (PASS names)**: {conc}" in saved
    flagged = next(ln for ln in saved.splitlines() if ln.startswith("- **cyclical flag**"))
    assert flagged == "- **cyclical flag**: SNDK (PASS), STX (PASS), WTCH (WATCHLIST)"


def test_csv_header_carries_both_lines(monkeypatch, capsys, tmp_path):
    _, saved = _run(monkeypatch, capsys, tmp_path,
                    [_co("SNDK", SNDK), _co("STX", STX)], fmt="csv")
    assert "# concentration (PASS names): Technology 2 of 2" in saved
    assert "# cyclical flag: SNDK (PASS), STX (PASS)" in saved


def test_report_section_and_header_lines_absent(monkeypatch, capsys, tmp_path):
    console, saved = _run(monkeypatch, capsys, tmp_path, [
        _co("LRCX", LRCX), _co("GOLD", LRCX, sector="Basic Materials", industry="Gold")])
    assert "CYCLICAL" not in console
    assert "concentration" not in console and "concentration" not in saved
    assert "cyclical flag" not in saved


def test_concentration_ignores_unknown_labels_and_non_pass_names():
    unknown = [evaluate(_co(t, LRCX, sector="Unknown", industry="")) for t in ("A", "B")]
    assert cli.concentration_line(unknown) is None
    one_pass = [evaluate(_co("A", LRCX)), evaluate(_watch("B", LRCX))]
    assert [r.status for r in one_pass] == [ScreenStatus.PASS, ScreenStatus.WATCHLIST]
    assert cli.concentration_line(one_pass) is None
    assert cli.concentration_line([]) is None


def test_concentration_lists_tied_sectors():
    rs = [evaluate(_co(t, LRCX, sector=s, industry=t)) for t, s in
          (("A", "Technology"), ("B", "Energy"), ("C", "Technology"), ("D", "Energy"))]
    assert cli.concentration_line(rs) == (
        "concentration (PASS names): Energy 2 of 4, Technology 2 of 4")


def test_needs_data_name_is_listed():
    r = evaluate(replace(_co("ADR", SNDK), forward_pe=None, forward_eps_growth=None))
    assert r.status is ScreenStatus.NEEDS_DATA
    assert cli.cyclical_line([r]) == "cyclical flag: ADR (NEEDS_DATA)"


def test_rejected_name_is_not_listed_but_keeps_its_export_value():
    r = evaluate(_co("DEBT", SNDK, total_debt=9000.0))
    assert r.status is ScreenStatus.REJECTED and r.margin_profile.cyclical
    assert cli.cyclical_line([r]) is None
    assert build_rows([r], [], {})[0]["cyclical"] is True


def test_export_columns(tmp_path):
    assert {"cyclical", "gm_stddev_3y"} <= set(COLUMNS)
    rs = [evaluate(_co("ON", SNDK)), evaluate(_co("OFF", LRCX)),
          evaluate(_co("NA", [None] * 4)), evaluate(ACCEPTANCE["PriceyButProfitable"])]
    rows = {row["ticker"]: row for row in build_rows(rs, [], {})}
    assert (rows["ON"]["cyclical"], rows["ON"]["gm_stddev_3y"]) == (True, "23.5")
    assert (rows["OFF"]["cyclical"], rows["OFF"]["gm_stddev_3y"]) == (False, "1.3")
    assert rows["NA"]["cyclical"] == rows["NA"]["gm_stddev_3y"] == "N/A"
    # A snapshot failer has no margin profile: unknown, not False.
    assert rows["PriceyButProfitable"]["cyclical"] == "N/A"
    export(tmp_path / "x.csv", "csv", Provenance("mock", "x", "s", "d", "d"), list(rows.values()))


# --- HARD INVARIANT: the flag never changes a verdict or the rank ------------
def _signature(companies, **kw):
    rs = [evaluate(c, **kw) for c in companies]
    return ([(r.ticker, r.status, r.passed, r.track, r.reasons) for r in rs],
            [r.ticker for r in rank(rs)], [r.ticker for r in rank(rs, mode="sector-relative")],
            [r.margin_profile.cyclical for r in rs if r.margin_profile])


@pytest.mark.parametrize("kw", [
    {}, {"consistency_years": 3, "consistency_mode": "strict"},
    {"consistency_years": 3, "consistency_mode": "trend"}])
def test_flag_does_not_change_verdicts_or_rank(monkeypatch, kw):
    mock = MockProvider()
    companies = [mock.fetch(t) for t in ("MSFT", "GOOGL", "CRWD", "DURABLE", "MOAT", "LEAKY",
                                         "FRESH", "OPAQUE", "DECEL", "NEWLY", "BURN",
                                         "ROLLUP", "LEVERED")]
    companies += list(ACCEPTANCE.values())
    companies += [_co("SNDK", SNDK), _co("APP", APP), _co("LRCX", LRCX), _watch("W", STX),
                  _co("DEBT", SNDK, total_debt=9000.0)]
    monkeypatch.setattr(screen, "CYCLICAL_GM_STDDEV_MIN", 0.0)
    *on, on_flags = _signature(companies, **kw)
    monkeypatch.setattr(screen, "CYCLICAL_GM_STDDEV_MIN", inf)
    *off, off_flags = _signature(companies, **kw)
    assert any(on_flags) and not any(off_flags)   # the patch really flips the flag
    assert on == off
