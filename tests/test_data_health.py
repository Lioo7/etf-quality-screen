"""Run-level data-health block (#13): pure, informational, never gates."""

import copy

from etf_screen.cli import Skipped, main
from etf_screen.health import compute_health
from etf_screen.screen import ScreenStatus, evaluate, rank
from test_screen import ACCEPTANCE, make

RUN = "2026-11-19"


def _co(ticker, sector="Technology", fwd_pe=28, growth=22, **kw):
    c = make(ticker, 30000, 24000, 12000, 1500, 1500, 1000, 1010, 270000, fwd_pe,
             growth, net_income=6000)
    c.sector = sector
    c.basis = kw.pop("basis", "TTM")
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def _health(results, skipped=(), source="Wikipedia", as_of=RUN, stale=False):
    return compute_health(results, list(skipped), source=source, as_of=as_of,
                          stale=stale, run_date=RUN)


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
    c.low_confidence = [f"consensus EPS converted EUR->USD at {rate:.4f} (2026-11-18)"]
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
