"""scripts/replay_diff.py (#78): the pure diff, and the worker against the current code.

The worker test replays a tiny synthetic snapshot through today's
``YFinanceProvider._fetch_uncached`` (no git worktree, no network). If a provider
change reads a ``yfinance.Ticker`` attribute the snapshot doesn't carry, or the stub
stops matching, this fails CI instead of silently breaking the replay tool.
"""

import importlib.util
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "replay_diff.py"
_spec = importlib.util.spec_from_file_location("replay_diff", SCRIPT)
rd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rd)


# --- pure diff ---------------------------------------------------------------------
def _row(status="REJECTED", track="—", basis="TTM", **kw):
    return {"status": status, "track": track, "basis": basis, "reasons": [], "notes": [],
            "growth": 10.0, "net_debt_to_fcf": 1.0, **kw}


def test_identical_replays_have_no_changes():
    a = {"AAA": _row(), "BBB": _row("PASS", "Track A")}
    assert rd.diff_rows(a, json.loads(json.dumps(a))) == ([], [], [])


def test_a_status_flip_carries_its_cause_columns_and_notes():
    a = {"APH": _row(basis="annual", net_debt_to_fcf=3.13, reasons=["Net Debt/FCF"],
                     notes=["metrics on ANNUAL basis"])}
    b = {"APH": _row("PASS", "Track A", net_debt_to_fcf=2.67, notes=["Q from SEC 10-Q"])}
    flips, routing, changed = rd.diff_rows(a, b)
    assert routing == [] and changed == []
    (f,) = flips
    assert f["status"] == ["REJECTED", "PASS"] and f["track"] == ["—", "Track A"]
    assert f["causes"] == {"basis": ["annual", "TTM"], "net_debt_to_fcf": [3.13, 2.67]}
    assert f["notes_added"] == ["Q from SEC 10-Q"]
    assert f["notes_removed"] == ["metrics on ANNUAL basis"]
    assert f["reasons"] == [["Net Debt/FCF"], []]
    text = rd.render({"ref": "a", "sha": "1", "sec": "off"},
                     {"ref": "b", "sha": "2", "sec": "off"}, a, b, {"date": "2026-11-23"})
    assert "APH    REJECTED -> PASS" in text and "net_debt_to_fcf 3.13 -> 2.67" in text


def test_a_track_change_alone_is_a_flip():
    flips, _, _ = rd.diff_rows({"X": _row("PASS", "Track A")}, {"X": _row("PASS", "Track B")})
    assert [f["ticker"] for f in flips] == ["X"]


def test_basis_change_with_the_same_verdict_is_routing_only():
    flips, routing, _ = rd.diff_rows({"ABT": _row(basis="annual", growth=5.7)},
                                     {"ABT": _row(basis="TTM", growth=10.1)})
    assert flips == []
    assert routing[0]["causes"] == {"basis": ["annual", "TTM"], "growth": [5.7, 10.1]}


def test_a_skip_or_a_missing_name_on_one_side_is_a_flip():
    a = {"S": {"status": "SKIPPED", "why": "no balance sheet"}, "M": _row()}
    b = {"S": _row()}
    flips, _, _ = rd.diff_rows(a, b)
    assert {f["ticker"]: f["status"] for f in flips} == {
        "M": ["REJECTED", "MISSING"], "S": ["SKIPPED", "REJECTED"]}
    assert next(f for f in flips if f["ticker"] == "S")["why"] == ["no balance sheet", None]


def test_same_verdict_with_new_reasons_or_values_is_listed():
    a = {"P": _row(reasons=["PEG = 2.5 (> 2.0)"]), "G": _row(growth=10.0),
         "S": {"status": "SKIPPED", "why": "no balance sheet"}, "N": _row(notes=["x"])}
    b = {"P": _row(reasons=["Rule of 40 = 30 (< 40)"]), "G": _row(growth=12.0),
         "S": {"status": "SKIPPED", "why": "timed out"}, "N": _row(notes=["y"])}
    flips, routing, changed = rd.diff_rows(a, b)
    assert flips == [] and routing == []
    assert [c["ticker"] for c in changed] == ["G", "P", "S"]  # notes alone: advisory


def test_fragility_is_compared_only_when_both_refs_compute_it():
    new = {"A": _row(fragility={"tax_rate_pct": 1.5}), "B": _row(fragility={"peg_low": 1.0})}
    assert rd.diff_rows({"A": _row(), "B": _row()}, new) == ([], [], [])
    moved = {**new, "A": _row(fragility={"tax_rate_pct": 2.5})}
    (change,) = rd.diff_rows(new, moved)[2]
    assert change["ticker"] == "A" and change["causes"] == {"tax_rate_pct": [1.5, 2.5]}


def test_status_counts():
    assert rd.status_counts({"a": _row(), "b": _row(), "c": _row("PASS")}) == {
        "REJECTED": 2, "PASS": 1}


# --- worker against the current code -------------------------------------------------
QUARTERS = ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30"]
FY = ["2025-12-31", "2024-12-31", "2023-12-31", "2022-12-31"]


def _frame(rows, dates):
    return pd.DataFrame(rows, index=pd.to_datetime(dates)).T


def _frames(balance=True):
    n = len(QUARTERS)
    d = {
        "q_inc": _frame({"Total Revenue": [130, 120, 115, 110, 100],
                         "Diluted Average Shares": [10] * n, "Net Income": [20] * n,
                         "Operating Income": [25] * n}, QUARTERS),
        "q_cf": _frame({"Operating Cash Flow": [30] * n, "Capital Expenditure": [-5] * n,
                        "Stock Based Compensation": [2] * n}, QUARTERS),
        "a_inc": _frame({"Total Revenue": [400, 350, 300, 260],
                         "Diluted Average Shares": [10, 10, 10, 10],
                         "Net Income": [70, 55, 45, 40], "Operating Income": [90, 80, 70, 60]},
                        FY),
        "a_cf": _frame({"Operating Cash Flow": [118, 100, 90, 80],
                        "Capital Expenditure": [-18, -15, -14, -12],
                        "Stock Based Compensation": [9, 8, 7, 6]}, FY),
        "estimates": None, "revenue_estimates": None, "earnings_history": None,
    }
    bal = _frame({"Cash And Cash Equivalents": [50] * n, "Total Debt": [20] * n,
                  "Goodwill": [10] * n, "Total Assets": [500] * n,
                  "Stockholders Equity": [300] * n}, QUARTERS)
    d["q_bal"], d["a_bal"] = (bal, None) if balance else (None, None)
    return d


def _info(**kw):
    return {"marketCap": 1_000, "currentPrice": 100.0, "currency": "USD",
            "financialCurrency": "USD", "sector": "Technology", "shortName": "Test",
            "firstTradeDateMilliseconds": 946_684_800_000,  # listed 2000-01-01
            "regularMarketTime": 1_795_208_400, **kw}  # last trade 2026-11-20


def test_pull_one_records_every_key_the_replay_stub_serves():
    from etf_screen import providers as P

    record = {**_frames(), "info": _info(financialCurrency="EUR")}

    class FakeTicker:
        def __getattr__(self, name):
            if name not in rd.ATTRS:
                raise AttributeError(name)
            return record[rd.ATTRS[name]]

    asked = []

    def fx(base, quote):
        asked.append((base, quote))
        return (1.1, "2026-11-21T00:00:00")

    d, err = rd.pull_one(P, FakeTicker(), "EURO", fx)
    assert err is None
    assert set(d) == set(rd.ATTRS.values())  # nothing the stub maps is left unsaved
    assert asked  # the FX pair a replay needs was recorded


def test_pull_one_stores_the_eps_trend_table():
    # Past consensus values can't be fetched later (#98).
    from etf_screen import providers as P

    trend = pd.DataFrame({"current": [6.7], "30daysAgo": [6.8]}, index=["+1y"])

    class FakeTicker:
        eps_trend = trend

        def __getattr__(self, name):
            raise AttributeError(name)

    d, _ = rd.pull_one(P, FakeTicker(), "TST", None)
    assert d["eps_trend"] is trend


def test_pull_one_reports_an_extraction_error_instead_of_swallowing_it():
    class Broken:
        DataUnavailable = RuntimeError

        def __getattr__(self, name):
            return lambda *a, **k: None

        @staticmethod
        def _repair_statements(*frames):
            return (*frames, [], None)

        @staticmethod
        def _extract_yf(*a, **k):
            raise TypeError("unexpected keyword 'fy0_q_inc'")

    _, err = rd.pull_one(Broken(), object(), "X", None)
    assert err == "TypeError: unexpected keyword 'fy0_q_inc'"


def _run_worker(tmp_path, snap, env_extra=None, tickers=None):
    out = tmp_path / "out.json"
    env = {k: v for k, v in os.environ.items() if k != "SEC_USER_AGENT"}
    env.update(env_extra or {})
    cmd = [sys.executable, "-I", str(SCRIPT), "_worker", str(ROOT), str(snap), str(out),
           "--offline"]
    if tickers:
        cmd += ["--tickers", tickers]
    subprocess.run(cmd, check=True, cwd=ROOT, env=env)
    return json.loads(out.read_text())


def _snapshot(tmp_path, names, fx=None):
    snap = tmp_path / "2026-11-23"
    snap.mkdir()
    for t, d in names.items():
        (snap / f"{t}.pkl").write_bytes(pickle.dumps(d))
    (snap / "tickers.json").write_text(json.dumps(sorted(names)))
    (snap / "meta.json").write_text(json.dumps({"date": "2026-11-23"}))
    (snap / "fx.pkl").write_bytes(pickle.dumps(fx or {}))
    return snap


def test_offline_sec_fill_fails_on_a_cache_miss_instead_of_a_request(tmp_path):
    gap = _frames()
    gap["q_inc"].loc["Total Revenue", pd.Timestamp("2026-06-30")] = float("nan")
    snap = _snapshot(tmp_path, {"GAP": {**gap, "info": _info()}})
    res = _run_worker(tmp_path, snap, {"SEC_USER_AGENT": "replay-test test@example.com"},
                      tickers="GAP,TYPO")
    assert res["meta"]["sec"] == "on, offline (cache only)"
    assert res["meta"]["sec_failed"] == 1
    assert any(n.startswith("SEC fill failed") for n in res["rows"]["GAP"]["notes"])
    assert res["rows"]["GAP"]["basis"] == "annual"
    assert res["rows"]["TYPO"] == {"status": "NOT_IN_SNAPSHOT"}


def test_worker_replays_a_synthetic_snapshot_through_the_current_code(tmp_path):
    snap = tmp_path / "2026-11-23"
    snap.mkdir()
    # Listed 2025-12-01: inside 12 months of the snapshot date 2026-11-23, outside of
    # any wall-clock date from December 2026 on, so RECENT_IPO proves evaluate's today.
    ipo_ms = int(pd.Timestamp("2025-12-01", tz="UTC").timestamp() * 1000)
    names = {"GOOD": {**_frames(), "info": _info()},
             "EURO": {**_frames(), "info": _info(financialCurrency="EUR")},
             "NEWCO": {**_frames(), "info": _info(firstTradeDateMilliseconds=ipo_ms)},
             "NOBAL": {**_frames(balance=False), "info": _info()},
             "GONE": {**_frames(), "info": _info(regularMarketTime=None)}}  # delisted (#91)
    for t, d in names.items():
        (snap / f"{t}.pkl").write_bytes(pickle.dumps(d))
    (snap / "tickers.json").write_text(json.dumps(sorted(names)))
    (snap / "meta.json").write_text(json.dumps({"date": "2026-11-23"}))
    fx = {("EUR", "USD"): (1.1, "2026-11-21T00:00:00"),
          ("USD", "EUR"): (1 / 1.1, "2026-11-21T00:00:00")}
    (snap / "fx.pkl").write_bytes(pickle.dumps(fx))

    out = tmp_path / "out.json"
    env = {k: v for k, v in os.environ.items() if k != "SEC_USER_AGENT"}
    subprocess.run([sys.executable, "-I", str(SCRIPT), "_worker", str(ROOT), str(snap),
                    str(out), "--offline"], check=True, cwd=ROOT, env=env)
    res = json.loads(out.read_text())
    rows = res["rows"]
    assert sorted(rows) == sorted(names)
    assert res["meta"]["unknown_attrs"] == [], "provider reads a Ticker attribute the " \
        "snapshot lacks: add it to replay_diff.ATTRS and the snapshot pull"
    assert res["meta"]["missing_fx"] == []
    assert res["meta"]["today"] == "2026-11-23"  # the provider's date.today() is pinned
    for t in ("GOOD", "EURO"):
        assert rows[t]["status"] not in ("ERROR", "SKIPPED"), rows[t]
        assert rows[t]["basis"] == "TTM"
    # A snapshot older than the eps_trend table replays with the revisions unknown (#98).
    assert "eps_trend" not in names["GOOD"]
    assert rows["GOOD"]["fragility"]["eps_rev_30d_pct"] is None
    assert rows["GOOD"]["fragility"]["sbc_latest_q_pct"] is not None
    assert rows["NEWCO"]["status"] == "RECENT_IPO"
    assert rows["NOBAL"]["status"] == "SKIPPED"
    assert rows["GONE"]["status"] == "SKIPPED" and "may be delisted" in rows["GONE"]["why"]
