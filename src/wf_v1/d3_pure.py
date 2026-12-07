"""D-3 adapter, option A (Auditor ruling 2026-12-06 8:09 PM CT, conditions (a)-(e)).

(a) Inputs: every input the pure v5 refit reads comes from a pin at full sha (config.PINS / D3_PINS / the candle manifest),
    and every such read must also be listed in the DE's D-3 input manifest (pin `d3_input_manifest`). Universe membership
    comes only from the as-of pins (universe_asof_daily dd3411ae, universe_asof_intervals 1cfc2684), never from
    history/universe/. Prices use the already-accepted candle pins.
(b) Code: the refit is the pure frozen copy in wf_v1/d3v5/ (generated from the live src/ modules; provenance shas in each
    file header). This module imports nothing from src/ outside wf_v1 (static test). While D-3 runs, refuse_unpinned()
    makes any open() of a path that is not on the allow-list (or of a src/ file outside wf_v1) raise.
(c) Identity with the live run_v5 refit on a fixture is tested in tests/test_wf_v1_d3.py; declared tolerance EXACT.
(e) If the pinned-input D-3 result differs from the historical schedule rows, run_d3 raises D3Differs with a report.
    There is no retry, no re-tune and no fallback path: one fit per cut, then compare, then stop or continue.
No file is read at import time."""
from __future__ import annotations

import builtins
import contextlib
import csv
import io as _io
import pathlib
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as K
from . import inputs as IO

D3_CUTS = (2019, 2022, 2023, 2024, 2025)


class D3Differs(RuntimeError):
    """(e): the pinned-input D-3 result differs from the historical schedule rows. The run stops here and reports."""
    def __init__(self, report):
        super().__init__(f"(e) D-3 pinned-input result differs from the historical v5 schedule; run stopped: {report}")
        self.report = report


class PinPending(IO.PinError):
    """A D-3 input pin is still an OPEN PLACEHOLDER."""


def pending_pins(ctx) -> list:
    return sorted(n for n in K.D3_PINS if not ctx.pins.get(n, (None, None, None))[1])


# ------------------------------------------------------------------ (b) open guard
@contextlib.contextmanager
def refuse_unpinned(ctx, code_root: Path | None = None):
    """Within the block, open() of a path under the data root that is not on ctx.allow_list() (governance reads
    excepted), or of a .py file under src/ outside wf_v1 or the L41 wm_v15 files, raises PinError. Library paths exempt."""
    from .held import _exempt
    code_root = Path(code_root or K.ROOT)
    root = Path(ctx.root).resolve()
    allow = ctx.allow_list()
    src = str(code_root / "src") + "/"
    code_ok = {str(code_root / f) for f in K.CODE_ALLOW_FILES}
    refused = []

    def check(f):
        if isinstance(f, int):
            return
        p = str(Path(f).resolve()) if not isinstance(f, (bytes,)) else f.decode()
        if p.startswith(src):
            if p in code_ok or any(p.startswith(str(code_root / d)) for d in K.CODE_ALLOW_DIRS):
                return
            refused.append(p); raise IO.PinError(f"D-3 open-trace: src file outside wf_v1 refused: {p}")
        if _exempt(p):
            return
        try:
            rel = str(Path(p).relative_to(root))
        except ValueError:
            refused.append(p); raise IO.PinError(f"D-3 open-trace: path outside the data root refused: {p}")
        if rel in K.GOVERNANCE_READS or rel in allow:
            return
        refused.append(rel); raise IO.PinError(f"D-3 open-trace: unpinned path refused: {rel}")

    o_open, o_io, o_popen = builtins.open, _io.open, pathlib.Path.open

    def h_open(f, *a, **k):
        check(f); return o_open(f, *a, **k)

    def h_popen(self, *a, **k):
        check(self); return o_popen(self, *a, **k)
    builtins.open = h_open; _io.open = h_open; pathlib.Path.open = h_popen
    try:
        yield refused
    finally:
        builtins.open, _io.open, pathlib.Path.open = o_open, o_io, o_popen


# ------------------------------------------------------------------ (a) pinned raw inputs, live load_raw_v5 semantics
def _csv_live(ctx, name) -> pd.DataFrame:
    """pd.read_csv(path, parse_dates=['date']).set_index('date') as the live loaders do, on the pinned bytes."""
    if not ctx.pins.get(name, (None, None))[1]:
        raise PinPending(f"{name!r} is an OPEN PLACEHOLDER (no pinned sha); D-3 cannot read it")
    return pd.read_csv(_io.BytesIO(IO.read_pinned(ctx, name)), parse_dates=["date"]).set_index("date")


def universe_from_asof(ctx) -> dict:
    """{ticker: (first_day, last_day or None)} from the as-of intervals pin; every ticker in the as-of daily pin must be
    in it. Only tickers with a candle-manifest pin are returned (BTC excluded). A ticker removed by the documented
    exclusion rule (IO.excluded_tickers) is not 'missing': it is absent from mem and I on purpose and is listed in the run
    record (held.first_steps_real 'excluded_tickers'); any other daily member without an interval row raises PinError."""
    mem, I = IO.load_universe_asof(ctx)           # Delta 5: excluded tickers (UNKNOWN listing, zero real candles) are already out
    man = ctx.candle_manifest()                   # of mem and I, recorded in IO.excluded_tickers(ctx); UNKNOWN/junk dates raise PinError
    out = {}
    for t, (lo, hi) in IO.interval_dates(I).items():
        if t == "BTC" or t not in man:
            continue
        out[t] = (lo, hi)
    daily = set().union(*mem.values()) if mem else set()
    missing = sorted(daily - set(out) - {"BTC"})
    if missing:
        raise IO.PinError(f"as-of daily members missing from the intervals/candle pins: {missing[:10]}")
    return out


def load_raw_pinned(ctx) -> dict:
    """The raw dict of data_v5.load_raw_v5(early=False), built from pins only. Series the cycle_only refit never consumes
    (taker_ratio, ex_in, ex_out; the twelve other v4 coinbase_* files; bus_* early files; product status) are not read."""
    pend = pending_pins(ctx)
    if pend:
        raise PinPending(f"D-3 pins still OPEN PLACEHOLDERS: {pend}")
    n0 = len(ctx.reads)
    raw = {"px": {"BTC": IO.load_candles(ctx, "BTC")}}
    for t, (lo, hi) in sorted(universe_from_asof(ctx).items()):
        d = IO.load_candles(ctx, t)
        d = d[(d.index >= lo) & ((d.index <= hi) if hi is not None else True)]
        if len(d):
            raw["px"][t] = d
    raw["fng"] = _csv_live(ctx, "fear_greed")["fng"]
    cm = _csv_live(ctx, "coinmetrics_BTC")
    raw["mvrv"] = cm["CapMVRVCur"].dropna()
    raw["ex_sply"] = cm["SplyExNtv"].dropna()
    raw["funding_btc"] = _csv_live(ctx, "funding_deribit_daily")["funding_1d"]
    raw["dgs10"] = _csv_live(ctx, "d3_fred_dgs10")["DGS10"].dropna()
    raw["dtb3"] = _csv_live(ctx, "dtb3")["DTB3"].dropna()
    raw["cm_cycle"] = _csv_live(ctx, "coinmetrics_BTC_cycle")
    check_manifest(ctx, ctx.reads[n0:])
    return raw


def check_manifest(ctx, reads) -> None:
    """Every (path, sha) read for D-3 must be a row (path, sha256) of the DE's D-3 input manifest (pinned sidecar
    cross-check reads and the four meta pins excepted)."""
    b = IO.read_pinned(ctx, "d3_input_manifest")
    rows = {(r["path"], r["sha256"]) for r in csv.DictReader(_io.StringIO(b.decode()))}
    meta = {ctx.pins[n][0] for n in ("d3_input_manifest", "candle_manifest", "universe_asof_daily", "universe_asof_intervals")}
    bad = sorted({(p, s) for p, s in reads if (p, s) not in rows and p not in meta and ctx.sidecars.get(p) != s})
    if bad:
        raise IO.PinError(f"D-3 reads not listed in the DE D-3 input manifest: {bad[:10]}")


# ------------------------------------------------------------------ the pure refit (frozen copy of run_v5.main's loop body)
def truncate(raw, before) -> dict:
    before = pd.Timestamp(before)
    out = {}
    for k, v in raw.items():
        if k == "px":
            out[k] = {a: d[d.index < before] for a, d in v.items()}
        elif hasattr(v, "index"):
            out[k] = v[v.index < before]
        else:
            out[k] = v
    return out


def fit_detail(raw, y, n=K.D3_N, seed=K.D3_SEED) -> dict:
    """Trade-year-y row from data truncated before y-01-01: 400 candidates of sample(n, seed) with alt_max = 0
    (cycle_only), each run from START with a snapshot at (y-1)-12-31, objective on the snapshot, top TOPK, ensemble."""
    from .d3v5 import run_v5 as RV, engine as EG, strategy_v5 as SV, data_v5 as DV, optimize as OP
    tr = truncate(raw, f"{y}-01-01")
    P = DV.build_panel_v5(tr)
    E = EG.Engine(P, lt_rule="age365")
    V = SV.compute_v5(P)
    cut = pd.Timestamp(f"{y-1}-12-31")
    params = [dict(p, alt_max=0.0) for p in RV.sample(n, seed)]
    objs = []
    for p in params:
        r = E.run(SV.CycleAltStrategy(V, E.assets, [(RV.START, p)], E.dates), RV.START, None, snapshots=(cut,), record=False)
        s = r["snapshots"][cut]
        objs.append(OP.objective(**{k: s[k] for k in ("after_tax", "years", "trades", "maxdd")}))
    objs = np.array(objs)
    top = np.argsort(-objs)[:RV.TOPK]
    ch = RV.ensemble([params[j] for j in top])
    row = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in ch.items()}
    return {"objs": objs, "top": top, "ensemble": ch, "row": row}


def fit_top10(raw, y):
    return fit_detail(raw, y)["row"]


def is_missing(v) -> bool:
    """None and NaN are the same missing value (pinned CSV blanks read as NaN; the refit returns None)."""
    if v is None:
        return True
    if isinstance(v, (float, np.floating)) and not isinstance(v, bool):
        return np.isnan(v)
    return False


def _norm(row, keys):
    out = []
    for k in keys:
        v = row[k]
        if is_missing(v):
            out.append(None)
        elif isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
            out.append(round(float(v), 3))
        else:
            out.append(v)
    return out


def compare(got: dict, pinned: dict, cuts) -> dict:
    report = {}
    for y in cuts:
        keys = sorted(pinned[y])
        if sorted(got[y]) != keys:
            report[str(y)] = {"keys": [sorted(got[y]), keys]}
            continue
        g, w = _norm(got[y], keys), _norm(pinned[y], keys)
        diff = {k: [a, b] for k, a, b in zip(keys, g, w) if a != b}
        if diff:
            report[str(y)] = diff
    return report


def run_d3(ctx, cuts=D3_CUTS, fit=None, raw=None) -> dict:
    """(c) D-3 on pins: load (guarded), fit each cut once (guarded), compare with the pinned v5 schedule rows. Any
    difference raises D3Differs (rule (e)); nothing is re-fitted or re-tuned."""
    fit = fit or fit_top10
    with refuse_unpinned(ctx) as refused:
        pinned = {y: p for y, p in IO.load_v5_schedule(ctx)}
        missing = [y for y in cuts if y not in pinned]
        if missing:
            raise RuntimeError(f"(c) pinned schedule lacks trade years {missing}")
        raw = load_raw_pinned(ctx) if raw is None else raw
        got = {y: fit(raw, y) for y in cuts}
    report = compare(got, pinned, cuts)
    out = {"cuts": list(cuts), "match": {str(y): str(y) not in report for y in cuts}, "refused": list(refused),
           "tolerance": K.D3_TOLERANCE, "ok": not report}
    if report:
        raise D3Differs({"differences": report, **out})
    return out
