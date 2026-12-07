"""v5 lookahead tests (cycle layer + alt layer + full universe). Run: python3 tests/test_lookahead_v5.py"""
import sys, copy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import pandas as pd
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v5 import compute_v5, CycleAltStrategy, V5_DEFAULT
from engine import Engine

rng = np.random.default_rng(11)


def rows(V, t):
    out = {}
    for name in ("sig", "top", "bot"):
        for k, v in V[name].loc[t].items():
            out[f"{name}:{k}"] = v
    for f in ("score", "ext", "age", "dvol", "above50"):
        for a, v in V["alt"][f].loc[t].items():
            out[f"alt_{f}:{a}"] = float(v)
    return pd.Series(out, dtype=float)


def same(a, b):
    a, b = a.align(b)
    return bool(np.all((a.isna() & b.isna()) | np.isclose(a.fillna(0), b.fillna(0), rtol=1e-9, atol=1e-12)))


def perturb(raw, t):
    r = copy.deepcopy(raw)
    for a, df in r["px"].items():
        m = df.index > t
        k = np.exp(np.cumsum(rng.normal(0, 0.08, m.sum())))
        for c in ["open", "high", "low", "close", "volume"]:
            df[c] = df[c].astype(float)
            df.loc[m, c] = df.loc[m, c] * k
    cm = r["cm_cycle"]; m = cm.index > t
    for c in ["PriceUSD", "CapMrktCurUSD", "CapMVRVCur", "IssTotUSD"]:
        cm[c] = cm[c].astype(float)
        cm.loc[m, c] = cm.loc[m, c] * np.exp(rng.normal(0, 0.3, m.sum()))
    for key in ["fng", "funding_btc", "ex_sply", "dtb3", "mvrv", "dgs10"]:
        s = r[key].copy(); mm = s.index > t
        s[mm] = s[mm] * np.exp(rng.normal(0, 0.3, mm.sum())); r[key] = s
    return r


def run(raw, p):
    P = build_panel_v5(raw); V = compute_v5(P); E = Engine(P)
    return E.run(CycleAltStrategy(V, E.assets, [("2016-03-01", p)], P["index"]), "2016-03-01")


def main():
    raw = load_raw_v5()
    P = build_panel_v5(raw); V = compute_v5(P)
    idx = P["index"]
    pool = idx[(idx >= "2016-06-01") & (idx <= idx[-2])]
    dates = list(pool[rng.choice(len(pool), 12, replace=False)]) + [pd.Timestamp("2021-06-17"), pd.Timestamp("2017-12-17"), idx[-2]]
    bad = []
    for t in dates:
        Vt = compute_v5(build_panel_v5(raw, asof=t))
        if not same(rows(V, t), rows(Vt, t)):
            a, b = rows(V, t).align(rows(Vt, t))
            diff = a.index[~((a.isna() & b.isna()) | np.isclose(a.fillna(0), b.fillna(0)))]
            bad.append((t.date(), list(diff)[:6]))
    print(f"[1] truncation test, {len(dates)} dates, {len(rows(V, dates[0]))} values each: {'PASS' if not bad else 'FAIL'}")
    for b in bad: print("   ", b)
    p = dict(V5_DEFAULT, alt_max=0.2, cooldown=7)
    base = run(raw, p)
    fails = 0
    for t in [pd.Timestamp(x) for x in ["2017-06-01", "2017-12-10", "2019-07-01", "2021-04-10", "2022-11-01", "2025-09-30"]]:
        alt = run(perturb(raw, t), p)
        db = {k: v for k, v in base["decisions"].items() if k <= t}
        da = {k: v for k, v in alt["decisions"].items() if k <= t}
        n = int((base["dates"] <= t).sum())
        ok = db == da and np.allclose(base["values"][:n], alt["values"][:n])
        fails += not ok
        print(f"[2] perturb after {t.date()}: {len(db)} decisions identical={db == da}, values identical="
              f"{np.allclose(base['values'][:n], alt['values'][:n])}, future changed={base['values'][-1] != alt['values'][-1]}")
    ok = not bad and fails == 0
    print("ALL V5 LOOKAHEAD TESTS PASS" if ok else "V5 LOOKAHEAD TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
