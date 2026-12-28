"""Run-level data-health block (#13): pure, informational, never gates."""

import copy
import threading

import pytest

from etf_screen import cli, sec
from etf_screen.cli import Skipped, main
from etf_screen.health import compute_health
from etf_screen.providers import (DataUnavailable, FMPProvider, MockProvider,
                                  _consensus_peg_inputs, _extract_yf, _sec_fill)
from etf_screen.screen import ScreenStatus, evaluate, rank
from test_screen import ACCEPTANCE, make
from test_sec_fill import NAN, REV_FACTS, TODAY, USD, FakeSec, _a, _facts, _q, _run

RUN = "2026-11-19"


def _co(ticker, sector="Technology", fwd_pe=28, growth=22, **kw):
    c = make(ticker, 30000, 24000, 12000, 1500, 1500, 1000, 1010, 270000, fwd_pe,
             growth, net_income=6000)
    c.sector = sector
    c.industry = "Some Industry"
    c.basis = kw.pop("basis", "TTM")
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def _health(results, skipped=(), source="Wikipedia", as_of=RUN, stale=False, **kw):
    return compute_health(results, list(skipped), source=source, as_of=as_of,
                          stale=stale, run_date=RUN, **kw)


def _text(h):
    return "\n".join(h.warnings)


def test_clean_run_has_no_warnings():
    results = [evaluate(_co(f"T{i}", fwd_pe=28 + i % 3)) for i in range(20)]
    h = _health(results)
    assert h.warnings == []
    assert h.facts  # the block still prints its facts


def test_nov19_energy_insufficient_history_all_in_one_sector():
    results = [evaluate(_co(f"E{i}", sector="Energy"), consistency_years=4)
               for i in range(6)]
    results += [evaluate(_co(f"T{i}")) for i in range(10)]
    assert sum(r.insufficient_history for r in results) == 6
    h = _health(results)
    assert "INSUFFICIENT_HISTORY" in _text(h) and "Energy" in _text(h)


def test_insufficient_history_spread_across_sectors_not_flagged():
    sectors = ["Energy", "Technology", "Utilities", "Industrials", "Materials", "Health"]
    results = [evaluate(_co(f"X{i}", sector=s), consistency_years=4)
               for i, s in enumerate(sectors)]
    assert "INSUFFICIENT_HISTORY" not in _text(_health(results))


def test_nov19_sbc_assumed_zero_flagged_with_count():
    results = [evaluate(_co(f"S{i}", sbc_assumed_zero=(i < 85))) for i in range(100)]
    h = _health(results)
    assert "SBC assumed 0" in _text(h) and "85" in _text(h)


def test_goodwill_and_debt_assumed_zero_counted():
    results = [evaluate(_co(f"G{i}", goodwill_assumed_zero=True, debt_assumed_zero=True))
               for i in range(10)]
    t = _text(_health(results))
    assert "goodwill assumed 0" in t and "total debt assumed 0" in t


def test_nov19_peg_median_below_band():
    # PEG = fwd_pe / growth: half at 0.40, half at 0.64 -> median 0.52, 50% below 0.5
    results = [evaluate(_co(f"P{i}", fwd_pe=8 if i % 2 else 12.8, growth=20))
               for i in range(20)]
    h = _health(results)
    assert "PEG median 0.52" in _text(h)
    assert "below 0.5" in _text(h) and "50%" in _text(h)


def test_peg_not_judged_on_tiny_sample():
    results = [evaluate(_co(f"P{i}", fwd_pe=10.4, growth=20)) for i in range(3)]
    assert "PEG" not in _text(_health(results))


def test_stale_constituents_and_age():
    h = _health([evaluate(_co("A"))], source="bundled static list",
                as_of="2026-03-01", stale=True)
    t = _text(h)
    assert "STALE" in t and "263" in "\n".join(h.facts + h.warnings)


def test_could_not_source_and_timeouts():
    skipped = [Skipped("A", "timed out after 60 s"), Skipped("B", "timed out after 60 s"),
               Skipped("C", "no balance sheet")]
    h = _health([evaluate(_co("Z"))], skipped)
    facts = "\n".join(h.facts)
    assert "could not source: 3" in facts and "timeouts: 2" in facts


def test_mostly_annual_basis_warns():
    results = [evaluate(_co(f"B{i}", basis="annual")) for i in range(12)]
    assert "annual basis" in _text(_health(results))


def _fx_name(ticker, fy0, rate, mcap, price, ni):
    c = _co(ticker, eps_fy0=fy0, current_price=price, market_cap=mcap,
            net_income_ttm=ni)
    fy1 = fy0 * 1.1
    c.low_confidence = _consensus_peg_inputs(
        price, "USD", fy0, fy1, "EUR", 10, fx=(rate, "2026-11-18"),
        source_forward_pe=price / (fy1 * rate))[2]
    return evaluate(c)


def test_fx_converted_names_listed_with_scale_ratio():
    # ratio = 5 x 1.1 x 1000 / 100 = 55 vs NI 50 -> 1.10 (inside [0.5, 2])
    ok = _fx_name("OKCO", 5, 1.1, 1000, 100, 50)
    # ratio = 55 vs NI 10 -> 5.5 (outside) -> manual review flag
    bad = _fx_name("BADCO", 5, 1.1, 1000, 100, 10)
    h = _health([ok, bad])
    t = "\n".join(h.facts + h.warnings)
    assert "OKCO" in t and "1.1000" in t and "1.10" in t
    assert "BADCO" in _text(h) and "manual review" in _text(h)
    assert "OKCO" not in _text(h)


def test_health_never_changes_verdicts():
    cos = [copy.deepcopy(c) for c in ACCEPTANCE.values()]
    for c in cos:
        c.sbc_assumed_zero = True
    results = [evaluate(c) for c in cos]
    before = copy.deepcopy(results)
    order_before = [r.ticker for r in rank(results)]
    _health(results, [Skipped("Q", "timed out after 60 s")])
    assert results == before
    assert [r.ticker for r in rank(results)] == order_before
    # evaluate() itself is independent of the run-level function
    again = [evaluate(copy.deepcopy(c)) for c in cos]
    assert [(r.status, r.passed, r.track) for r in again] == \
        [(r.status, r.passed, r.track) for r in results]
    assert any(r.status is ScreenStatus.PASS for r in results)


def test_mock_run_prints_block_and_exports_header(capsys, tmp_path):
    out = tmp_path / "x.md"
    rc = main(["--provider", "mock", "--tickers", "MSFT,GOOGL,CRWD", "--no-cache",
               "--export", "md", "--out", str(out)])
    assert rc == 0
    assert "Data health" in capsys.readouterr().out
    assert "data health" in out.read_text()


def test_fx_scale_ratio_with_converted_market_cap():
    # EUR statements, USD price, EUR consensus: market_cap is already in EUR (D18),
    # so 5 EUR x 1.1 x (1000 / 1.1) EUR-cap / $100 = 50 EUR vs NI 50 EUR -> 1.00.
    r = _fx_name("ADRCO", 5, 1.1, 1000 / 1.1, 100, 50)
    r.company.market_cap_converted = True
    h = _health([r])
    assert "ratio 1.00" in "\n".join(h.facts) and h.warnings == []


# --- "could not source" by cause: reasons come from the provider code that raises them ---
def _fact(h, start):
    """The one fact line starting with ``start``."""
    hits = [f for f in h.facts if f.startswith(start)]
    assert len(hits) == 1, h.facts
    return hits[0]


def _skip(ticker, drop_inc=None, drop_cf=None, **kw):
    """Skip ``ticker`` through ``_extract_yf`` on annual frames lacking one row."""
    a_inc, a_cf = _a()
    a_inc = a_inc.drop(index=drop_inc) if drop_inc else a_inc
    a_cf = a_cf.drop(index=drop_cf) if drop_cf else a_cf
    with pytest.raises(DataUnavailable) as exc:
        _extract_yf(ticker, q_inc=kw.get("q_inc"), a_inc=kw.get("a_inc", a_inc), q_cf=None,
                    a_cf=a_cf, info=USD)
    return Skipped(ticker, str(exc.value))


def _capex_skips(k):
    return [_skip(f"REIT{i}", drop_cf="Capital Expenditure") for i in range(k)]


def _ok(k):
    return [evaluate(_co(f"T{i}")) for i in range(k)]


def test_same_sourcing_cause_warns_with_every_ticker():
    skipped = [_skip(t, drop_inc="Diluted Average Shares") for t in ("APH", "ASML")]
    assert skipped[0].reason == "APH: no diluted share history from yfinance"
    h = _health(_ok(516), skipped)
    assert _fact(h, "could not source, ") == (
        "could not source, no diluted share history from yfinance: 2 (APH, ASML)")
    assert h.warnings == ["2 names skipped for the same cause, no diluted share history "
                          "from yfinance: APH, ASML"]


SOURCE_CHANGED = "the data source probably changed; check the yfinance version"


@pytest.mark.parametrize("ok, skips, warns", [
    (0, 503, True),   # yfinance 1.4.1 on 2026-12-28: every name lost its share row (#84)
    (4, 5, True),     # 5 of 9
    (5, 5, False),    # exactly half is not most
    (0, 4, False),    # too few names to tell
])
def test_most_names_skipped_for_one_cause_points_at_the_source(ok, skips, warns):
    skipped = [_skip(f"T{i}", drop_inc="Diluted Average Shares") for i in range(skips)]
    h = _health(_ok(ok), skipped)
    assert (SOURCE_CHANGED in _text(h)) is warns
    if warns:  # one warning, with a count instead of every ticker
        assert h.warnings == [
            f"{skips} of {ok + skips} names skipped for one cause, no diluted share "
            f"history from yfinance: {SOURCE_CHANGED}"]


def test_mass_capex_skip_points_at_the_source_once():
    h = _health(_ok(1), _capex_skips(9))
    assert len(h.warnings) == 1 and SOURCE_CHANGED in h.warnings[0]


@pytest.mark.parametrize("provider, reason", [
    ("yfinance", "timed out after 60 s"),
    ("fmp", "unexpected error: 429 Client Error"),
    ("fmp", "balance sheet missing cash / total assets / total equity"),
    ("mock", "no mock data")])
def test_a_mass_skip_yfinance_did_not_cause_does_not_blame_it(provider, reason):
    skipped = [Skipped(f"T{i}", reason) for i in range(9)]
    h = _health(_ok(1), skipped, provider=provider)
    assert h.warnings and SOURCE_CHANGED not in _text(h)


def test_the_run_passes_its_provider_to_the_health_block(capsys):
    main(["--provider", "mock", "--tickers", "A1,A2,A3,A4,A5,A6"])
    out = capsys.readouterr().out
    assert "6 names skipped for the same cause" in out and SOURCE_CHANGED not in out


def test_usual_capex_gap_is_a_fact_not_a_warning():
    # 8 REITs and VEEV on the 2026-11-23 snapshot, once financials left the count (#9).
    h = _health(_ok(509), _capex_skips(9))
    assert _fact(h, "could not source, ") == (
        "could not source, annual capex unavailable from yfinance: 9 "
        "(REIT0, REIT1, REIT2, REIT3, REIT4, +4 more)")
    assert h.warnings == []


@pytest.mark.parametrize("ok, capex, warns", [
    (496, 22, True),  # the pre-#9 level: financials are being skipped again
    (120, 5, True),   # 5 of 125 attempted: exactly 4% and 5 names
    (121, 5, False),  # 5 of 126: under 4%
    (4, 4, False),    # 50%, but only 4 names
])
def test_capex_gap_warns_only_when_unusually_wide(ok, capex, warns):
    h = _health(_ok(ok), _capex_skips(capex))
    assert ("annual capex unavailable" in _text(h)) is warns


@pytest.mark.parametrize("k, warns", [(3, False), (4, False), (5, True), (6, True)])
def test_recent_sbc_gaps_are_a_fact_and_warn_from_five_names(k, warns):
    skipped = []
    for i in range(k):  # two dates, one cause (FANG by quarter, others by year)
        a_inc, a_cf = (df.astype(float) for df in _a())
        a_cf.loc["Stock Based Compensation", a_cf.columns[0]] = NAN
        q_inc, q_cf = _q() if i % 2 else (None, None)
        if i % 2:
            q_cf = q_cf.drop(index="Stock Based Compensation")
        with pytest.raises(DataUnavailable) as exc:
            _extract_yf(f"S{i}", q_inc=q_inc, a_inc=a_inc, q_cf=q_cf, a_cf=a_cf, info=USD)
        skipped.append(Skipped(f"S{i}", str(exc.value)))
    h = _health(_ok(500), skipped)
    names = [f"S{i}" for i in range(k)]
    fact = _fact(h, "could not source, recently reported SBC missing from yfinance: ")
    assert f": {k} (" in fact and all(n in fact for n in names)
    assert len(h.warnings) == warns
    if warns:
        assert all(n in h.warnings[0] for n in names)


def test_causes_group_across_dates_and_numbers():
    skipped = []
    for t, end in (("AAA", "2026-06-30"), ("BBB", "2026-03-31")):
        rev = [NAN if d == end else v for d, v in
               zip(["2026-09-30", "2026-06-30", "2026-03-31"], [130, 120, 115])]
        q_inc, _ = _q(**{"Total Revenue": rev + [110, 100]})
        skipped.append(_skip(t, q_inc=q_inc, a_inc=_a()[0].iloc[:, :1]))
    assert "2026-06-30" in skipped[0].reason and "2026-03-31" in skipped[1].reason
    h = _health(_ok(1), skipped)
    assert _fact(h, "could not source, ") == (
        "could not source, annual revenue history too short (N year(s)) from yfinance; "
        "quarterly revenue missing: 2 (AAA, BBB)")
    assert "AAA, BBB" in _text(h)


def test_a_ticker_inside_the_message_does_not_split_a_cause(monkeypatch):
    class Forbidden:
        status_code = 403

    monkeypatch.setattr("requests.get", lambda *_, **__: Forbidden())
    provider = FMPProvider(api_key="x")
    skipped = [cli._screen_one(provider, t, None) for t in ("APH", "ASML")]
    h = _health(_ok(1), skipped)
    assert ": 2 (APH, ASML)" in _fact(h, "could not source, ")


def test_single_skip_is_a_fact_only():
    h = _health(_ok(5), [_skip("ONE", drop_inc="Net Income")])
    assert "net income unavailable" in _fact(h, "could not source, ") and h.warnings == []


def test_real_provider_deadline_counts_as_a_timeout_and_warns_once():
    release = threading.Event()

    class Slow(MockProvider):
        def _fetch_uncached(self, ticker):
            release.wait(30)
            return super()._fetch_uncached(ticker)

    provider = Slow(fetch_timeout=0.02)
    try:
        one = cli._screen_one(provider, "MSFT", None)
        two = cli._screen_one(provider, "CRWD", None)
    finally:
        release.set()
    assert _fact(_health(_ok(1), [one]), "evaluated: ") == (
        "evaluated: 1; not applicable: 0; could not source: 1; timeouts: 1")
    h = _health(_ok(1), [one, two])
    assert h.warnings == ["2 fetch timeout(s): a re-run may recover them"]


# --- data mechanisms: SEC fill, annual-basis causes, growth basis -----------------
def _gap_result(client, **rows):
    """A name with a revenue gap at 2026-06-30, filled and extracted as the provider does."""
    q_inc, q_cf = _q(**{"Total Revenue": [130, NAN, 115, 110, 100], **rows})
    return evaluate(_run(client, q_inc, q_cf)[0])


def _filled():
    return _gap_result(FakeSec(_facts(Revenues=REV_FACTS)))


def _no_fact():
    return _gap_result(FakeSec(_facts(Revenues=[f for f in REV_FACTS
                                                if f["end"] != "2026-06-30"])))


def test_sec_fill_outcomes_are_counted_and_quiet_when_healthy():
    # The third name has a filled revenue gap AND an unfilled EBIT gap: counted once.
    both = _gap_result(FakeSec(_facts(Revenues=REV_FACTS)),
                       **{"Operating Income": [25, NAN, 25, 25, 25]})
    assert any(n.startswith("SEC has no usable fact") for n in both.company.low_confidence)
    h = _health([_filled(), _no_fact(), both] + _ok(3))
    assert _fact(h, "SEC fill: ") == "SEC fill: filled 2, no usable fact 1, failed 0, off 0"
    assert "SEC fill" not in _text(h)


@pytest.mark.parametrize("client, counts", [
    (FakeSec(sec.SecError("HTTP 500")), "failed 1, off 0"),
    (None, "failed 0, off 1"),
])
def test_sec_fill_failed_or_off_warns(client, counts):
    h = _health([_gap_result(client)] + _ok(3))
    assert _fact(h, "SEC fill: ") == f"SEC fill: filled 0, no usable fact 0, {counts}"
    assert "SEC fill failed for" in _text(h)


def test_sec_fill_precedence_failed_off_filled_no_fact():
    q_inc, q_cf = _q(**{"Total Revenue": [130, NAN, 115, 110, 100]})
    order = [_sec_fill("TST", q_inc, q_cf, USD, client, TODAY)[2] for client in (
        FakeSec(sec.SecError("HTTP 500")), None, FakeSec(_facts(Revenues=REV_FACTS)),
        FakeSec(_facts()))]
    names = ("failed", "off", "filled", "no usable fact")
    for i, name in enumerate(names):
        c = _co("X")
        c.low_confidence = [n for notes in reversed(order[i:]) for n in notes]
        assert f"{name} 1" in _fact(_health([evaluate(c)]), "SEC fill: ")


def test_annual_causes_and_growth_basis_mix():
    def gap(end):
        i = ["2026-09-30", "2026-06-30", "2026-03-31"].index(end)
        rev = [130, 120, 115, 110, 100]
        rev[i] = NAN
        return evaluate(_run(None, *_q(**{"Total Revenue": rev}), info={
            **USD, "financialCurrency": None})[0])

    no_sbc = _q()
    no_sbc = evaluate(_run(None, no_sbc[0], no_sbc[1].drop(
        index="Stock Based Compensation"))[0])
    blend = evaluate(_run(None, *_q())[0])
    h = _health([gap("2026-06-30"), gap("2026-03-31"), no_sbc, blend] + _ok(1))
    assert _fact(h, "annual basis by cause: ") == (
        "annual basis by cause: quarterly revenue missing (2); "
        "quarterly SBC not reported by source (1)")
    assert _fact(h, "growth basis: ") == "growth basis: annual 3, FY+quarter blend 1, TTM 1"


# --- INSUFFICIENT_HISTORY concentration, assumed-zero names, one block per run --------
@pytest.mark.parametrize("energy, warns", [(7, True), (6, False)])
def test_insufficient_history_concentration_threshold(energy, warns):
    others = ["Technology", "Utilities", "Industrials", "Materials"]
    sectors = ["Energy"] * energy + others[:10 - energy]
    results = [evaluate(_co(f"X{i}", sector=s), consistency_years=4)
               for i, s in enumerate(sectors)]
    assert sum(r.insufficient_history for r in results) == 10
    assert (f"{energy} of 10 INSUFFICIENT_HISTORY names are in Energy"
            in _text(_health(results))) is warns


def test_assumed_zero_lists_pass_and_watchlist_names_only():
    passed = evaluate(_co("PASSCO", sbc_assumed_zero=True))
    watch = evaluate(_co("AWATCH", fwd_pe=60, sbc_assumed_zero=True))
    rejected = evaluate(_co("REJ", goodwill=900, total_assets=1000, sbc_assumed_zero=True))
    assert [r.status for r in (passed, watch, rejected)] == [
        ScreenStatus.PASS, ScreenStatus.WATCHLIST, ScreenStatus.REJECTED]
    h = _health([passed, watch, rejected])
    assert _fact(h, "SBC assumed 0") == "SBC assumed 0: 3 (PASS/WATCHLIST: AWATCH, PASSCO)"
    assert _fact(h, "goodwill assumed 0") == "goodwill assumed 0: 0"


def test_health_is_computed_once_per_run(monkeypatch, tmp_path, capsys):
    calls = []

    def spy(*args, **kw):
        calls.append(kw)
        return compute_health(*args, **kw)

    monkeypatch.setattr(cli, "compute_health", spy)
    out = tmp_path / "x.csv"
    assert main(["--provider", "mock", "--tickers", "MSFT,NOPE", "--no-cache",
                 "--export", "csv", "--out", str(out)]) == 0
    assert len(calls) == 1
    printed, exported = capsys.readouterr().out, out.read_text()
    line = "could not source, no mock data: 1 (NOPE)"
    assert f"  {line}" in printed and f"# data health: {line}" in exported


# --- NOT_APPLICABLE financials and unchecked applicability (#9) -----------------------
def _fin(ticker, industry, **kw):
    kw.setdefault("total_assets", 10.7 * 30000)
    return evaluate(_co(ticker, sector="Financial Services", industry=industry, **kw))


def test_not_applicable_names_are_counted_apart_from_the_screened_ones():
    banks = [_fin(f"B{i}", "Banks - Regional", basis="annual", sbc_assumed_zero=True,
                  goodwill_assumed_zero=True, debt_assumed_zero=True,
                  low_confidence=["SEC fill failed: x"]) for i in range(20)]
    h = _health(_ok(10) + banks)
    assert "evaluated: 10; not applicable: 20; " in _fact(h, "evaluated: ")
    assert _fact(h, "SBC assumed 0") == "SBC assumed 0: 0"
    assert _fact(h, "basis: ") == "basis: TTM 10"
    assert _fact(h, "growth basis: ") == "growth basis: TTM 10"
    assert h.warnings == []


def test_capex_gap_share_counts_not_applicable_names_as_attempted():
    banks = [_fin(f"B{i}", "Banks - Regional") for i in range(26)]
    h = _health(_ok(100) + banks, _capex_skips(5))  # 5 of 131, not 5 of 105
    assert h.warnings == []


def test_a_lender_that_lost_its_label_warns():
    cof, v = _fin("COF", ""), _fin("V", "Credit Services", total_assets=2.1 * 30000)
    assert cof.passed and v.passed
    h = _health([cof, v])
    assert _fact(h, "applicability not checked") == (
        "applicability not checked: 1 (PASS/WATCHLIST: COF)")
    assert len(h.warnings) == 1 and "COF" in h.warnings[0] and "V" not in h.warnings[0]


def test_unchecked_watchlist_name_warns_and_a_rejected_one_does_not():
    watch = _fin("AWATCH", "", fwd_pe=60)
    rej = _fin("REJ", "", goodwill=300000)
    assert watch.watchlist and rej.status is ScreenStatus.REJECTED
    assert "AWATCH" in _text(_health([watch, rej]))
    h = _health([rej])
    assert _fact(h, "applicability not checked") == "applicability not checked: 1"
    assert h.warnings == []


def test_corrected_and_unchecked_revenue_are_facts_naming_the_shortlist():
    results = [evaluate(_co(t, revenue_check=v, **kw)) for t, v, kw in (
        ("GOOD", "ok", {}), ("FIXED", "corrected", {}),
        ("REJ", "corrected", {"revenue_ttm_prior": 30000}), ("BARE", "not checked", {}))]
    h = _health(results)
    assert _fact(h, "revenue from Cost Of Revenue") == (
        "revenue from Cost Of Revenue + Gross Profit (Total Revenue wrong or absent): 2 "
        "(PASS/WATCHLIST: FIXED)")
    assert _fact(h, "revenue not cross-checked") == (
        "revenue not cross-checked (no cost or gross profit rows): 1 (PASS/WATCHLIST: BARE)")
    assert h.warnings == []


def test_revenue_check_facts_are_absent_when_the_provider_does_not_check():
    assert not any("revenue" in f for f in _health(_ok(3)).facts)
