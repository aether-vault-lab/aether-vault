"""Code-freeze checks (c) D-3 cut recheck and (f) E3 true-lag re-score. Per AV Auditor ruling (i) (memo 1883eec4,
manifest L59 amendment) both are built and tested on synthetic fixtures before CODE FROZEN and run on real history only
after AUDITOR SIGNOFF scope=FREEZE and the owner's own OK. The real-history entry points refuse until then."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as K


class HeldUntilSignoff(RuntimeError):
    pass


D3_CUTS = (2019, 2022, 2023, 2024, 2025)
E3_TRUE_LAG_RANGE_H = (1.95, 65.5)


def d3_recheck(fit_top10, data, pinned_rows: dict, cuts=D3_CUTS) -> dict:
    """(c): for each trade year Y in cuts, fit_top10(data truncated before Y-01-01, Y) must return the same top-10
    parameter rows as pinned_rows[Y]. Returns {Y: bool}; the run does not start unless all are True."""
    out = {}
    for y in cuts:
        cut = pd.Timestamp(f"{y}-01-01")
        trunc = {k: (v[v.index < cut] if hasattr(v, "index") else v) for k, v in data.items()}
        out[y] = list(fit_top10(trunc, y)) == list(pinned_rows[y])
    return out


def require_authorised(auth) -> None:
    """The real-history first steps run only with evidence of AUDITOR SIGNOFF scope=FREEZE (the run_gate evidence) and
    of the owner's own OK (an OWNER_RUN_OK manifest record for this plan, after the sign-off; runner._owner_ok)."""
    if not isinstance(auth, dict) or not auth.get("gate") or not auth.get("owner_ok"):
        raise HeldUntilSignoff("real-history first steps run only after AUDITOR SIGNOFF scope=FREEZE and the owner's own OK")


def d3_recheck_pinned(ctx, fit_top10, data, cuts=D3_CUTS) -> dict:
    """(c) against the pinned v5 schedule rows (seed 42, cycle_only; inputs.load_v5_schedule). fit_top10(trunc, Y) must
    return the trade-year-Y parameter row (the ensemble of the top-10 fits) from data truncated before Y-01-01."""
    from . import inputs as IO
    pinned = {y: p for y, p in IO.load_v5_schedule(ctx)}
    missing = [y for y in cuts if y not in pinned]
    if missing:
        raise RuntimeError(f"(c) pinned schedule lacks trade years {missing}")
    from . import d3_pure as D3
    keys = sorted(pinned[cuts[0]])
    norm = lambda row: D3._norm(row, keys)          # None and NaN compare equal (MUST A)
    want = {y: norm(pinned[y]) for y in cuts}
    got = d3_recheck(lambda d, y: norm(fit_top10(d, y)), data, want, cuts)
    return {"cuts": list(cuts), "match": {str(y): bool(v) for y, v in got.items()}, "ok": all(got.values())}


def d3_recheck_real(ctx, auth, fit_top10=None, data=None, cuts=D3_CUTS) -> dict:
    """(c) on real history through the pure pinned-input adapter (wf_v1/d3_pure.py, D-3 option A). Refuses while any D-3
    pin is an OPEN PLACEHOLDER. A difference from the historical schedule raises d3_pure.D3Differs: the run stops and
    reports, and nothing is re-tuned (condition (e)). fit_top10/data are a test seam only."""
    from . import d3_pure as D3
    require_authorised(auth)
    pend = D3.pending_pins(ctx)
    if pend:
        raise HeldUntilSignoff(f"(c) D-3 real re-run: D-3 input pins still OPEN PLACEHOLDERS {pend}")
    return D3.run_d3(ctx, cuts=cuts, fit=fit_top10, raw=data)


def e3_votes_at_lags(e3_daily_fn, prem, cal, lags_h) -> dict:
    """(f): E3 daily votes for each lag in lags_h (hours); report-only versus the 66 h primary."""
    return {float(l): e3_daily_fn(prem, cal, l)[0] for l in lags_h}


def e3_votes_at_empirical_lag(prem, cal, lag_by_day: np.ndarray, e3_states_fn) -> np.ndarray:
    """(f): per-day lag (hours) from the empirical availability series, clipped to E3_TRUE_LAG_RANGE_H."""
    st, _ = e3_states_fn(prem)
    hidx = prem.index
    lag = np.clip(np.asarray(lag_by_day, float), *E3_TRUE_LAG_RANGE_H)
    dec = (cal + pd.Timedelta(days=1)).tz_localize("UTC")
    out = np.zeros(len(cal), bool)
    for i in range(len(cal)):
        cutoff = dec[i] - pd.Timedelta(hours=1) - pd.Timedelta(hours=float(lag[i]))
        p = hidx.searchsorted(cutoff, side="right") - 1
        out[i] = p >= 0 and st[p] == "HALF"
    return out


def empirical_lag_by_day(vision_raw: pd.DataFrame, cal) -> np.ndarray:
    """Per-day E3 history lag (hours) from the Vision pin: median of available_at - (ts + 1 h) over rows whose vintage is
    not 'backfill', for bars of that UTC day; a day with no such row takes the 65.5 h cap of the empirical range. The
    result is clipped to 1.95..65.5 h by e3_votes_at_empirical_lag."""
    v = vision_raw
    lag = np.full(len(cal), E3_TRUE_LAG_RANGE_H[1])
    if "vintage" not in v.columns or "available_at" not in v.columns:
        return lag
    live = v[v["vintage"].astype(str) != "backfill"]
    if live.empty:
        return lag
    ts = pd.to_datetime(live["ts"], utc=True); av = pd.to_datetime(live["available_at"], utc=True)
    h = (av - (ts + pd.Timedelta(hours=1))).dt.total_seconds() / 3600.0
    by = pd.Series(h.to_numpy(), index=ts.dt.tz_convert(None).dt.normalize()).groupby(level=0).median()
    m = by.reindex(cal).to_numpy(float)
    return np.where(np.isfinite(m), m, lag)


def _vec_sha(x) -> str:
    return hashlib.sha256(np.asarray(x, dtype=np.uint8).tobytes()).hexdigest()


def e3_rescore(ctx, cal, expect_first_hour=None) -> dict:
    """(f) report-only re-score at the true lag versus the 66 h primary. Load-only inputs plus E3 votes; no replay, no
    return. expect_first_hour (SHOULD 3): on real pins '2019-05-31 15:00 UTC'; a mismatch fails the step."""
    from . import inputs as IO, voters as VT
    inp = VT.load_inputs(ctx)
    prem = inp["e3"]
    if prem is None:
        raise RuntimeError("(f) E3 premium unavailable")
    _st, first = VT.e3_states(prem)
    if expect_first_hour is not None and (first is None or pd.Timestamp(first) != pd.Timestamp(expect_first_hour)):
        raise RuntimeError(f"(f) E3 first usable hour {first} != {expect_first_hour}")
    prim = VT.e3_daily(prem, cal, K.E3_LAG_H)[0]
    ends = e3_votes_at_lags(VT.e3_daily, prem, cal, E3_TRUE_LAG_RANGE_H)
    lag = empirical_lag_by_day(IO._parquet(ctx, "e3_vision_btc_1h"), cal)
    emp = e3_votes_at_empirical_lag(prem, cal, lag, VT.e3_states)
    return {"first_usable_hour": str(first), "lag_h_primary": K.E3_LAG_H, "lag_range_h": list(E3_TRUE_LAG_RANGE_H),
            "days": int(len(cal)), "differ_vs_primary": {"lag_1.95": int((ends[1.95] != prim).sum()),
            "lag_65.5": int((ends[65.5] != prim).sum()), "empirical": int((emp != prim).sum())},
            "vote_sha256": {"primary": _vec_sha(prim), "lag_1.95": _vec_sha(ends[1.95]), "lag_65.5": _vec_sha(ends[65.5]),
                            "empirical": _vec_sha(emp)}, "ok": True}


def e3_rescore_real(ctx, auth, cal) -> dict:
    require_authorised(auth)
    return e3_rescore(ctx, cal, expect_first_hour="2019-05-31 15:00:00+00:00")


def _exempt(p: str) -> bool:
    roots = {sys.prefix, sys.base_prefix, sysconfig.get_paths()["stdlib"], sysconfig.get_paths()["purelib"],
             sysconfig.get_paths()["platlib"], "/usr/share/zoneinfo", "/dev", "/proc", "/etc/localtime", "/usr/lib/python3"}
    try:
        import site
        roots |= set(site.getsitepackages()) | {site.getusersitepackages()}
    except Exception:
        pass
    return any(p == r or p.startswith(r.rstrip("/") + "/") for r in roots if r)


def ac_trace(ctx, code_root: Path | None = None, timeout=3600) -> dict:
    """(ac)(1)/(2) load-only trace in a child process. Every opened path under the data root must be on the allow-list
    with a matching sha (governance reads excepted by name); every opened path under the code root's src/ must be a
    wf_v1 file or one of the three L41 wm_v15 files; library paths are exempt. Every imported module whose file is under
    the code root's src/ must be such a file too (an allow-list of repo modules, so no unlisted repo import passes)."""
    code_root = Path(code_root or K.ROOT)
    root = Path(ctx.root)
    tmp = Path(tempfile.mkdtemp(prefix="wf_ac_trace_"))
    cfgp, outp = tmp / "cfg.json", tmp / "out.json"
    cfgp.write_text(json.dumps(dict(src=str(code_root / "src"), root=str(root), pins=ctx.pins, sidecars=ctx.sidecars,
                                    data_end=ctx.data_end, out=str(outp))))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1"); env.pop("PYTHONPATH", None)
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("_trace_load.py")), str(cfgp)], capture_output=True,
                       text=True, env=env, cwd=str(root), timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"(ac) trace child failed: {r.stderr[-2000:]}")
    out = json.loads(outp.read_text())
    allow = ctx.allow_list()
    src = str(code_root / "src") + "/"
    code_ok = {str(code_root / f) for f in K.CODE_ALLOW_FILES}
    bad_data, bad_code, seen = [], [], {}
    for p in sorted(set(out["opened"])):
        if p.startswith(src):
            if p.endswith(".py") and (p in code_ok or any(p.startswith(str(code_root / d)) for d in K.CODE_ALLOW_DIRS)):
                continue
            if p.rstrip("/") in (src.rstrip("/"), str(code_root / "src/wf_v1"), str(code_root / "src/wm_v15")):
                continue                                         # import-system directory listings
            bad_code.append(p); continue
        if _exempt(p) or p in (str(cfgp), str(outp)):
            continue
        try:
            rel = str(Path(p).relative_to(root))
        except ValueError:
            bad_data.append(p); continue
        if rel in K.GOVERNANCE_READS:
            continue
        if rel not in allow or not Path(p).is_file() or hashlib.sha256(Path(p).read_bytes()).hexdigest() != allow[rel]:
            bad_data.append(rel); continue
        seen[rel] = allow[rel]
    mods = set(out["modules"])

    def code_allowed(path):
        return path.endswith(".py") and (path in code_ok or any(path.startswith(str(code_root / d)) for d in K.CODE_ALLOW_DIRS))
    bad_mods = sorted(m for m, f in out.get("module_files", {}).items() if f.startswith(src) and not code_allowed(f))
    for f, s in K.WM15_FROZEN.items():
        if hashlib.sha256((code_root / f).read_bytes()).hexdigest() != s:
            bad_code.append(f + " (sha drift vs MANIFEST L41)")
    body = json.dumps(sorted(seen.items())).encode()
    res = {"n_opened": len(set(out["opened"])), "n_inputs": len(seen), "inputs_sha256": hashlib.sha256(body).hexdigest(),
           "bad_data": bad_data, "bad_code": bad_code, "bad_modules": bad_mods,
           "wm15_imported": sorted(m for m in mods if m.startswith("wm_v15")),
           "d3_pending": out.get("d3_pending", []), "d3_loaded": not out.get("d3_pending") and out.get("d3_n_px", 0) > 0,
           "ok": not (bad_data or bad_code or bad_mods)}
    return res


def ac_trace_real(ctx, auth) -> dict:
    """On real history the trace must also have loaded the D-3 inputs (all D-3 pins set); otherwise it is not ok."""
    require_authorised(auth)
    r = ac_trace(ctx)
    if not r["d3_loaded"]:
        r["ok"] = False
    return r


def first_steps_real(ctx, auth, cal, d3_adapter=None) -> dict:
    """The held real-history first steps, in order: (ac) load-only trace, (c) D-3, (f) re-score. Any failure raises;
    the result (with its sha256) goes into the run record before any walk-forward output."""
    require_authorised(auth)
    out = {}
    ac = ac_trace_real(ctx, auth)
    if not ac["ok"]:
        raise RuntimeError(f"(ac) real load-only trace failed: {ac}")
    out["ac"] = ac
    fit, data = (d3_adapter or (None, None))
    d3 = d3_recheck_real(ctx, auth, fit, data)
    if not d3["ok"]:
        raise RuntimeError(f"(c) D-3 real re-run failed: {d3}")
    out["d3"] = d3
    out["f"] = e3_rescore_real(ctx, auth, cal)
    from . import inputs as IO                    # Delta 5: the excluded tickers are part of the run record (and its sha256)
    IO.load_universe_asof(ctx)                    # fills asof_daily_member_days_removed for each excluded ticker
    out["excluded_tickers"] = {t: dict(v) for t, v in sorted(IO.excluded_tickers(ctx).items())}
    out["sha256"] = hashlib.sha256(json.dumps(out, sort_keys=True, default=str).encode()).hexdigest()
    return out
