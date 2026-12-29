"""Same-snapshot replay diff: one raw provider snapshot, two git refs, every flip (#78).

Dev tooling, not part of ``etf_screen``. Run from the repo root:

    .venv/bin/python scripts/replay_diff.py snapshot [--universe qqq,spy] [--date D]
    .venv/bin/python scripts/replay_diff.py diff [--snapshot D] [--a main] [--b HEAD]
        [--tickers T1,T2] [--offline] [--json out.json]

``snapshot`` pulls the raw Yahoo frames ``YFinanceProvider`` reads, one pickle per name,
into ``data/snapshots/raw/<date>/`` (git-ignored), with ``fx.pkl`` (every FX pair the
extraction asked for), ``tickers.json``, ``meta.json`` and, when ``SEC_USER_AGENT`` is
set, the SEC companyfacts the D25 fill reads (``sec/``). Resumable: complete pickles
are kept. No price history is stored: the IPO date and the last trade time come from
``info``, and entry timing is advisory.

``diff`` checks each ref out into a temporary ``git worktree`` (``--b WORKTREE`` uses
the working tree as is, uncommitted edits included) and replays the snapshot through
that ref's own ``YFinanceProvider._fetch_uncached`` and ``screen.evaluate`` (CLI
defaults: 3 years, trend, 12-month IPO seasoning). Only ``yfinance.Ticker`` is
stubbed, from the pickles, and ``date.today()`` is pinned to the snapshot date, so
the replay doesn't depend on provider helper names that change between refs. It
prints status counts per ref, every verdict flip (status or track) with the cause
columns that differ and the notes added or removed, the routing-only changes
(basis moved, verdict unchanged), and the names whose reasons, skip cause or cause
columns changed under the same verdict. It is a report, never a gate: exit code 0.

SEC fill: on when ``SEC_USER_AGENT`` is set (env or the repo ``.env``; never
printed), reading ``<snapshot>/sec/``. ``--offline`` turns a cache miss into a
failed fill instead of a request.

Blind spots: no price history, so ``closes`` is always None (no entry timing / HOT,
``current_price`` never falls back to the last close, and a listing date is never checked
against the first price bar, D30); a PR that touched those paths shows no change here.
SEC facts are cached trimmed to the concepts the *snapshot-time* code maps
(``sec._trim``), so a PR adding a concept without a ``CACHE_SCHEMA`` bump replays without
it offline.

Snapshot format: pickles of yfinance's pandas frames, so they need a compatible
pandas to load (versions are in ``meta.json``). Parquet / JSON is a #16 decision.
"""
from __future__ import annotations

import argparse
import inspect
import json
import math
import os
import pickle
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SNAPSHOTS = REPO / "data" / "snapshots" / "raw"
WORKTREE = "WORKTREE"

#: yfinance.Ticker attribute -> snapshot key (both of yfinance's spellings).
ATTRS = {
    "quarterly_income_stmt": "q_inc", "quarterly_financials": "q_inc",
    "income_stmt": "a_inc", "financials": "a_inc",
    "quarterly_cashflow": "q_cf", "quarterly_cash_flow": "q_cf",
    "cashflow": "a_cf", "cash_flow": "a_cf",
    "quarterly_balance_sheet": "q_bal", "quarterly_balancesheet": "q_bal",
    "balance_sheet": "a_bal", "balancesheet": "a_bal",
    "info": "info", "earnings_estimate": "estimates",
    "revenue_estimate": "revenue_estimates", "earnings_history": "earnings_history",
    "eps_trend": "eps_trend",
}
#: Result / Company numbers shown when they differ between refs.
CAUSES = ("basis", "growth", "rule40", "p_s", "peg", "net_debt_to_fcf", "sbc_pct",
          "roic", "goodwill_to_assets")
#: Fragility figures (#98), compared only between refs that both compute them.
FRAGILITY = ("peg_cushion_pct", "peg_low", "peg_high", "eps_rev_30d_pct", "eps_rev_90d_pct",
             "tax_rate_pct", "sbc_latest_q_pct", "receivables_chg_pts")
STATUS_ORDER = ("PASS", "WATCHLIST", "NEEDS_DATA", "RECENT_IPO", "INSUFFICIENT_HISTORY",
                "REJECTED", "NOT_APPLICABLE", "PRE_REVENUE", "NOT_EVALUABLE", "SKIPPED",
                "ERROR")


# --- pure diff ---------------------------------------------------------------------
def _same(x, y) -> bool:
    if isinstance(x, float) and isinstance(y, float):
        return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12)
    return x == y


def _change(t: str, x: dict, y: dict) -> dict:
    nx, ny = x.get("notes") or [], y.get("notes") or []
    out = {"ticker": t, "status": [x["status"], y["status"]],
           "track": [x.get("track"), y.get("track")],
           "causes": {k: [x.get(k), y.get(k)] for k in CAUSES
                      if not _same(x.get(k), y.get(k))},
           "notes_added": [n for n in ny if n not in nx],
           "notes_removed": [n for n in nx if n not in ny]}
    fx, fy = x.get("fragility"), y.get("fragility")
    if fx is not None and fy is not None:
        out["causes"].update({k: [fx.get(k), fy.get(k)] for k in FRAGILITY
                              if not _same(fx.get(k), fy.get(k))})
    if x.get("reasons") != y.get("reasons"):
        out["reasons"] = [x.get("reasons"), y.get("reasons")]
    if x.get("why") != y.get("why"):
        out["why"] = [x.get("why"), y.get("why")]
    return out


def diff_rows(a: dict, b: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """``(flips, routing, changed)`` between two ``{ticker: row}`` replays.

    A flip is a status or track change (a name present on one side only is one, as
    ``MISSING``); routing is a basis change with the verdict unchanged; changed is the
    same verdict and basis with different reasons, skip cause or cause columns.
    Notes alone (advisory) don't list a name outside these buckets.
    """
    missing = {"status": "MISSING"}
    flips, routing, changed = [], [], []
    for t in sorted(set(a) | set(b)):
        x, y = a.get(t, missing), b.get(t, missing)
        if (x["status"], x.get("track")) != (y["status"], y.get("track")):
            flips.append(_change(t, x, y))
        elif x.get("basis") != y.get("basis"):
            routing.append(_change(t, x, y))
        else:
            c = _change(t, x, y)
            if c["causes"] or "reasons" in c or "why" in c:
                changed.append(c)
    return flips, routing, changed


def status_counts(rows: dict) -> dict:
    counts: dict = {}
    for r in rows.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}"
    return "—" if v is None else str(v)


def render(meta_a: dict, meta_b: dict, a: dict, b: dict, snap_meta: dict) -> str:
    flips, routing, changed = diff_rows(a, b)
    lines = [f"replay {snap_meta.get('date')} ({len(set(a) | set(b))} names)  "
             f"a = {meta_a['ref']} {meta_a['sha']}  b = {meta_b['ref']} {meta_b['sha']}"]
    for side, m in (("a", meta_a), ("b", meta_b)):
        lines.append(f"  {side}: SEC fill {m['sec']}")
        if m.get("unknown_attrs"):
            lines.append(f"  {side}: WARNING code read yfinance attributes the snapshot "
                         f"lacks: {', '.join(m['unknown_attrs'])}")
        if m.get("sec_failed"):
            lines.append(f"  {side}: SEC fill failed for {m['sec_failed']} names "
                         "(offline cache miss or SEC error)")
        if m.get("missing_fx"):
            lines.append(f"  {side}: FX pairs not in the snapshot (None): "
                         f"{', '.join(m['missing_fx'])}")
    ca, cb = status_counts(a), status_counts(b)
    keys = [s for s in STATUS_ORDER if s in ca or s in cb]
    keys += sorted((set(ca) | set(cb)) - set(keys))
    lines.append(f"\n{'status':22}{'a':>6}{'b':>6}")
    lines += [f"{s:22}{ca.get(s, 0):>6}{cb.get(s, 0):>6}" for s in keys]

    def block(title, items):
        lines.append(f"\n{title} ({len(items)})")
        for x in items:
            lines.append(f"  {x['ticker']:7}{x['status'][0]} -> {x['status'][1]}  "
                         f"{_fmt(x['track'][0])} -> {_fmt(x['track'][1])}")
            if x["causes"]:
                lines.append("         " + "; ".join(
                    f"{k} {_fmt(v[0])} -> {_fmt(v[1])}" for k, v in x["causes"].items()))
            if "why" in x:
                lines.append(f"         why: {_fmt(x['why'][0])} -> {_fmt(x['why'][1])}")
            if "reasons" in x:
                gone = [r for r in x["reasons"][0] or [] if r not in (x["reasons"][1] or [])]
                new = [r for r in x["reasons"][1] or [] if r not in (x["reasons"][0] or [])]
                lines.extend(f"         - reason: {r}" for r in gone)
                lines.extend(f"         + reason: {r}" for r in new)
            lines.extend(f"         - {n}" for n in x["notes_removed"])
            lines.extend(f"         + {n}" for n in x["notes_added"])

    block("verdict flips", flips)
    block("routing only (basis changed, verdict unchanged)", routing)
    block("same verdict, reasons / skip cause / values changed", changed)
    return "\n".join(lines)


# --- worker: runs inside one ref ---------------------------------------------------
def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v if isinstance(v, str) else None
    return None if math.isnan(f) else f


def _pin_today(pin: date) -> None:
    """Replace ``date`` in every loaded ``etf_screen`` module with one whose today() is pinned."""

    class _Meta(type):
        def __instancecheck__(cls, obj):
            return isinstance(obj, date)

        def __subclasscheck__(cls, sub):
            return issubclass(sub, date)

    class PinnedDate(date, metaclass=_Meta):
        @classmethod
        def today(cls):
            return pin

    for name, mod in list(sys.modules.items()):
        if name.split(".")[0] == "etf_screen" and getattr(mod, "date", None) is date:
            mod.date = PinnedDate


class _NoNetwork:
    def get(self, *_, **__):
        import requests
        raise requests.ConnectionError("replay --offline: not in the snapshot's SEC cache")


def worker(ref_root: Path, snap: Path, offline: bool, tickers: list[str] | None) -> dict:
    """Replay ``snap`` through the code at ``ref_root``; returns ``{"meta", "rows"}``.

    Imports ``etf_screen`` from ``ref_root``, so call it in a fresh process.
    """
    sys.path.insert(0, str(ref_root))
    import pandas as pd
    import yfinance

    snap_meta = json.loads((snap / "meta.json").read_text()) if (snap / "meta.json").exists() \
        else {"date": snap.name}
    pin = date.fromisoformat(snap_meta["date"])
    fx_path = snap / "fx.pkl"
    fx = pickle.loads(fx_path.read_bytes()) if fx_path.exists() else {}
    unknown, missing_fx = set(), set()
    current: dict = {}

    def load(symbol):
        if current.get("t") != symbol:
            path = snap / f"{symbol}.pkl"
            current.update(t=symbol, d=pickle.loads(path.read_bytes()) if path.exists() else {})
        return current["d"]

    class SnapshotTicker:
        def __init__(self, symbol, *_, **__):
            self.ticker = symbol

        def __getattr__(self, name):
            if name not in ATTRS:
                unknown.add(name)
                raise AttributeError(f"replay: Ticker.{name} is not in the snapshot")
            return load(self.ticker).get(ATTRS[name])

        def history(self, *_, **__):
            if not self.ticker.endswith("=X"):
                raise RuntimeError("replay: the snapshot holds no price history")
            pair = (self.ticker[:3], self.ticker[3:6])
            hit = fx.get(pair)
            if pair not in fx:
                missing_fx.add(self.ticker)
            if not hit:
                return pd.DataFrame({"Close": []})
            return pd.DataFrame({"Close": [hit[0]]}, index=[pd.Timestamp(hit[1])])

    yfinance.Ticker = SnapshotTicker
    from etf_screen import providers, screen
    try:
        from etf_screen import sec
        from etf_screen.cache import DiskCache
    except ImportError:  # a ref before #74
        sec = None
    _pin_today(pin)

    kwargs, sec_mode = {}, "n/a (ref predates the SEC fill)"
    params = inspect.signature(providers.YFinanceProvider.__init__).parameters
    if "fetch_timeout" in params:
        kwargs["fetch_timeout"] = 0
    if sec is not None and "sec_client" in params:
        cache = DiskCache("sec")
        cache.dir = snap / "sec"
        client = sec.client_from_env(cache)
        if client is None:
            sec_mode = "off (SEC_USER_AGENT unset)"
        else:
            sec_mode = "on, offline (cache only)" if offline else "on (cache, then SEC)"
            if offline:
                if not hasattr(client, "_session"):
                    raise SystemExit("replay: SecClient has no _session; --offline can't "
                                     "block requests (update replay_diff.worker)")
                client._session = _NoNetwork()
        kwargs["sec_client"] = client
    provider = providers.YFinanceProvider(cache=None, **kwargs)
    ev_params = inspect.signature(screen.evaluate).parameters
    ev_kwargs = {k: v for k, v in (("consistency_years", 3), ("consistency_mode", "trend"),
                                   ("ipo_seasoning_months", 12), ("today", pin))
                 if k in ev_params}

    names = tickers or [t for t in json.loads((snap / "tickers.json").read_text())
                        if (snap / f"{t}.pkl").exists()]
    rows = {}
    for t in names:
        if not (snap / f"{t}.pkl").exists():
            rows[t] = {"status": "NOT_IN_SNAPSHOT"}
            continue
        try:
            c = provider._fetch_uncached(t)
            r = screen.evaluate(c, **ev_kwargs)
        except providers.DataUnavailable as exc:
            rows[t] = {"status": "SKIPPED", "why": str(exc)}
            continue
        except Exception as exc:  # the CLI skips these too; kept apart to show drift
            rows[t] = {"status": "ERROR", "why": f"{type(exc).__name__}: {exc}"}
            continue
        row = {"status": r.status.name, "track": r.track,
               "reasons": list(r.reasons), "notes": list(c.low_confidence),
               "basis": getattr(c, "basis", None)}
        for k in CAUSES[1:]:
            row[k] = _num(getattr(r, k, None))
        if hasattr(screen, "fragility"):
            f = screen.fragility(r)
            row["fragility"] = {k: _num(getattr(f, k, None)) for k in FRAGILITY}
        rows[t] = row
    sec_failed = sum(any(n.startswith("SEC fill failed") for n in r.get("notes", []))
                     for r in rows.values())
    return {"meta": {"sec": sec_mode, "today": providers.date.today().isoformat(),
                     "sec_failed": sec_failed,
                     "unknown_attrs": sorted(unknown),
                     "missing_fx": sorted(missing_fx)}, "rows": rows}


# --- diff: git refs -> two workers --------------------------------------------------
def _git(*args, cwd=REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def _env() -> dict:
    """The environment plus the repo ``.env`` (never overriding, never printed)."""
    env = dict(os.environ)
    try:
        text = (REPO / ".env").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return env
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        env.setdefault(key, value)
    return env


def _spawn(root: Path, snap: Path, out: Path, offline: bool, tickers: str | None):
    cmd = [sys.executable, "-I", str(Path(__file__).resolve()), "_worker",
           str(root), str(snap), str(out)]
    if offline:
        cmd.append("--offline")
    if tickers:
        cmd += ["--tickers", tickers]
    return subprocess.Popen(cmd, cwd=root, env=_env())


def cmd_diff(args) -> int:
    snap = SNAPSHOTS / args.snapshot if args.snapshot else max(
        p for p in SNAPSHOTS.iterdir() if p.is_dir())
    if not (snap / "tickers.json").exists():
        sys.exit(f"no snapshot at {snap}")
    snap_meta = (json.loads((snap / "meta.json").read_text())
                 if (snap / "meta.json").exists() else {"date": snap.name})
    with tempfile.TemporaryDirectory(prefix="replay-") as tmp:
        tmp = Path(tmp)
        sides, added, procs = {}, [], {}
        try:
            for side, ref in (("a", args.a), ("b", args.b)):
                if ref == WORKTREE:
                    dirty = " +uncommitted" if _git("status", "--porcelain") else ""
                    sides[side] = (ref, _git("rev-parse", "--short", "HEAD") + dirty, REPO)
                    continue
                sha = _git("rev-parse", "--short", f"{ref}^{{commit}}")
                root = tmp / side
                _git("worktree", "add", "--detach", "--quiet", str(root), sha)
                added.append(root)
                sides[side] = (ref, sha, root)
            procs = {s: _spawn(root, snap, tmp / f"{s}.json", args.offline, args.tickers)
                     for s, (_, _, root) in sides.items()}
            failed = [s for s, p in procs.items() if p.wait() != 0]
            if failed:
                sys.exit(f"replay of {', '.join(sides[s][0] for s in failed)} failed")
        finally:
            for p in procs.values():
                if p.poll() is None:
                    p.kill()
                    p.wait()
            for root in added:
                r = subprocess.run(["git", "worktree", "remove", "--force", str(root)],
                                   cwd=REPO, capture_output=True, text=True)
                if r.returncode:
                    print(f"warning: could not remove worktree {root}: {r.stderr.strip()}",
                          file=sys.stderr)
            subprocess.run(["git", "worktree", "prune"], cwd=REPO, capture_output=True)
        res = {s: json.loads((tmp / f"{s}.json").read_text()) for s in sides}
    meta = {s: {**res[s]["meta"], "ref": sides[s][0], "sha": sides[s][1]} for s in sides}
    print(render(meta["a"], meta["b"], res["a"]["rows"], res["b"]["rows"], snap_meta))
    if args.json:
        flips, routing, changed = diff_rows(res["a"]["rows"], res["b"]["rows"])
        Path(args.json).write_text(json.dumps(
            {"snapshot": snap_meta, "meta": meta, "flips": flips, "routing": routing,
             "changed": changed,
             "a": res["a"]["rows"], "b": res["b"]["rows"]}, indent=1, default=str))
    return 0


# --- snapshot: pull raw frames -------------------------------------------------------
def pull_one(P, tk, t: str, fx_lookup) -> tuple[dict, str | None]:
    """The snapshot record for one name (every ``ATTRS`` key), and an FX-recording error.

    ``_extract_yf`` runs only to record the FX pairs a replay asks for. A
    DataUnavailable there is a normal skip; any other error is returned, so a
    signature change can't silently leave ``fx.pkl`` empty.
    """
    d = {"q_inc": P._df(tk, "quarterly_income_stmt", "quarterly_financials"),
         "a_inc": P._df(tk, "income_stmt", "financials"),
         "q_cf": P._df(tk, "quarterly_cashflow", "quarterly_cash_flow"),
         "a_cf": P._df(tk, "cashflow", "cash_flow"),
         "q_bal": P._df(tk, "quarterly_balance_sheet", "quarterly_balancesheet"),
         "a_bal": P._df(tk, "balance_sheet", "balancesheet"),
         "info": P._info(tk), "estimates": P._yf_estimates(tk),
         "revenue_estimates": P._yf_revenue_estimates(tk),
         "earnings_history": P._yf_earnings_history(tk), "eps_trend": P._yf_eps_trend(tk)}
    try:  # the stored frames stay raw; the extraction reads them as the provider does
        q_inc, a_inc, q_cf, a_cf, *_ = P._repair_statements(
            d["q_inc"], d["a_inc"], d["q_cf"], d["a_cf"])
        P._extract_yf(t, q_inc=q_inc, a_inc=a_inc, q_cf=q_cf,
                      a_cf=a_cf, info=d["info"], q_bal=d["q_bal"],
                      a_bal=d["a_bal"], estimates=d["estimates"], fx_lookup=fx_lookup,
                      revenue_estimates=d["revenue_estimates"],
                      earnings_history=d["earnings_history"], fy0_q_inc=q_inc)
    except P.DataUnavailable:
        pass
    except Exception as exc:
        return d, f"{type(exc).__name__}: {exc}"
    return d, None


def cmd_snapshot(args) -> int:
    sys.path.insert(0, str(REPO))
    import pandas
    import yfinance as yf

    from etf_screen import providers as P, sec
    from etf_screen.cache import DiskCache
    from etf_screen.constituents import resolve_union

    day = date.fromisoformat(args.date) if args.date else date.today()
    out = SNAPSHOTS / day.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    fx_path = out / "fx.pkl"
    fx_memo = pickle.loads(fx_path.read_bytes()) if fx_path.exists() else {}
    lock = threading.Lock()

    def fx(base, quote):
        with lock:
            if (base, quote) in fx_memo:
                return fx_memo[(base, quote)]
        v = P._yf_fx_close(f"{base}{quote}=X")
        with lock:
            fx_memo[(base, quote)] = v
        return v

    def good(t):
        path = out / f"{t}.pkl"
        if not path.exists():
            return False
        d = pickle.loads(path.read_bytes())
        return bool(d.get("info")) and d.get("q_inc") is not None

    fx_errors: dict = {}

    def pull(t):
        d, err = pull_one(P, yf.Ticker(t), t, fx)
        if err:
            fx_errors[t] = err
        (out / f"{t}.pkl").write_bytes(pickle.dumps(d))
        with lock:
            fx_path.write_bytes(pickle.dumps(fx_memo))

    def work(names, pause):
        for t in names:
            if good(t):
                continue
            try:
                pull(t)
            except Exception as exc:
                print(f"{t}: {type(exc).__name__}", flush=True)
            time.sleep(pause)

    if args.tickers:
        names = sorted({t.strip().upper() for t in args.tickers.split(",") if t.strip()})
    else:
        names = sorted({t.replace(".", "-") for t in
                        resolve_union(args.universe.split(",")).tickers})
    (out / "tickers.json").write_text(json.dumps(names))
    print(f"{len(names)} names -> {out}", flush=True)
    threads = [threading.Thread(target=work, args=(names[i::2], args.throttle))
               for i in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    for attempt in range(3):
        bad = [t for t in names if not good(t)]
        print(f"retry pass {attempt}: {len(bad)} incomplete", flush=True)
        if not bad:
            break
        time.sleep(60 * (attempt + 1))
        work(bad, 2 * args.throttle)
    bad = [t for t in names if not good(t)]

    os.environ.update({k: v for k, v in _env().items() if k == sec.USER_AGENT_ENV})
    cache = DiskCache("sec")
    cache.dir = out / "sec"
    client = sec.client_from_env(cache)
    sec_names, sec_failed = 0, []
    if client is not None:  # prefetch what the D25 fill will read, so replays run offline
        for t in names:
            path = out / f"{t}.pkl"
            if not path.exists():
                continue
            d = pickle.loads(path.read_bytes())
            if d["q_inc"] is None or d["q_cf"] is None:
                continue
            q_inc, _, q_cf, *_ = P._repair_statements(
                d["q_inc"], d["a_inc"], d["q_cf"], d["a_cf"])
            _, _, notes = P._sec_fill(t, q_inc, q_cf, d["info"], client, day)
            sec_names += 1
            if any(n.startswith("SEC fill failed") for n in notes):
                sec_failed.append(t)
    meta = {"date": day.isoformat(), "universe": None if args.tickers else args.universe,
            "names": len(names), "incomplete": bad, "git_sha": _git("rev-parse", "HEAD"),
            "yfinance": yf.__version__, "pandas": pandas.__version__,
            "sec_prefetched": client is not None, "sec_failed": sec_failed,
            "fx_record_errors": fx_errors,
            "format": "pickle of yfinance frames (Parquet/JSON: #16)"}
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    sec_msg = (f"checked {sec_names} names, facts cached where a gap needs them"
               if client else "skipped (SEC_USER_AGENT unset)")
    print(f"done: {len(names) - len(bad)} complete, {len(bad)} incomplete: {bad}; "
          f"SEC {sec_msg}", flush=True)
    if sec_failed:
        print(f"WARNING: SEC fill failed for {len(sec_failed)} names, so offline replays "
              f"of them lack SEC facts; rerun to retry: {sec_failed}", flush=True)
    if fx_errors:
        print(f"WARNING: FX recording failed (extraction error) for {sorted(fx_errors)}",
              flush=True)
    os._exit(0)  # yfinance can leave non-daemon threads behind


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot", help="pull a raw Yahoo snapshot")
    s.add_argument("--universe", default="qqq,spy")
    s.add_argument("--tickers", help="comma list instead of a universe")
    s.add_argument("--date", help="folder date (default today)")
    s.add_argument("--throttle", type=float, default=0.5, help="seconds between names")
    d = sub.add_parser("diff", help="replay a snapshot through two refs")
    d.add_argument("--snapshot", help="snapshot date (default the newest)")
    d.add_argument("--a", default="main", help="base ref (default main)")
    d.add_argument("--b", default="HEAD", help=f"compared ref (default HEAD; {WORKTREE} = "
                   "the working tree, uncommitted edits included)")
    d.add_argument("--tickers", help="comma list (default every name in the snapshot)")
    d.add_argument("--offline", action="store_true", help="never request SEC")
    d.add_argument("--json", help="also write flips, routing and both replays here")
    w = sub.add_parser("_worker")
    w.add_argument("root")
    w.add_argument("snap")
    w.add_argument("out")
    w.add_argument("--offline", action="store_true")
    w.add_argument("--tickers")
    args = p.parse_args(argv)
    if args.cmd == "snapshot":
        return cmd_snapshot(args)
    if args.cmd == "diff":
        return cmd_diff(args)
    tickers = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else None
    res = worker(Path(args.root), Path(args.snap), args.offline, tickers)
    Path(args.out).write_text(json.dumps(res, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
