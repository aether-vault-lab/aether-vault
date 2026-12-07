"""v6 lookahead tests (every v6 cycle signal + the v6 strategy). Run: python3 tests/test_lookahead_v6.py
[1] truncation: at 15 dates, every v6 raw signal (pp/dk/pct/div/lth + reference-peak age), every v6
    family ramp (at two threshold settings) and every v5 cycle signal must equal the value computed
    from data cut off at that date.
[2] scrambled future: all prices, Coin Metrics columns and external series after date t are scrambled;
    every decision and account value up to t must be identical (two v6 settings)."""
import sys, copy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import pandas as pd
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v6 import compute_v6, CycleV6Strategy, V6_DEFAULT
from cycle_v6 import family_ramps
from engine import Engine

rng = np.random.default_rng(23)
P_ALT = dict(V6_DEFAULT, wt_mvrv_z=0.0, wt_fng=0.0, wt_fam_pct=0.0, pp_hot=0.55, dk_hot=0.9, pct_hot=0.95,
             bot_min_agree=1, smooth=7, cooldown=7, top_th=0.35, top_step=0.08)


def rows(V, t):
    out = {}
    for name in ("sig", "top", "bot", "v6f"):
        for k, v in V[name].loc[t].items():
            out[f"{name}:{k}"] = v
    for tag, (a, b, c) in {"famA": (0.7, 1.0, 0.98), "famB": (0.55, 0.9, 0.95)}.items():
        for k, v in family_ramps(V["v6f"], a, b, c).loc[t].items():
            out[f"{tag}:{k}"] = v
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
    for c in cm.columns:   # every Coin Metrics column, incl. supply and fees used by v6
        cm[c] = cm[c].astype(float)
        cm.loc[m, c] = cm.loc[m, c] * np.exp(rng.normal(0, 0.3, m.sum()))
    for key in ["fng", "funding_btc", "ex_sply", "dtb3", "mvrv", "dgs10"]:
        s = r[key].copy(); mm = s.index > t
        s[mm] = s[mm] * np.exp(rng.normal(0, 0.3, mm.sum())); r[key] = s
    return r


def run(raw, p):
    P = build_panel_v5(raw); V = compute_v6(P); E = Engine(P)
    return E.run(CycleV6Strategy(V, E.assets, [("2016-03-01", p)], P["index"]), "2016-03-01")


def main():
    raw = load_raw_v5()
    P = build_panel_v5(raw); V = compute_v6(P)
    idx = P["index"]
    pool = idx[(idx >= "2016-06-01") & (idx <= idx[-2])]
    dates = list(pool[rng.choice(len(pool), 10, replace=False)]) + [pd.Timestamp(x) for x in
             ["2018-02-03", "2021-06-23", "2021-11-08", "2022-05-11"]] + [idx[-2]]   # incl. peak-confirmation days
    bad = []
    for t in dates:
        Vt = compute_v6(build_panel_v5(raw, asof=t))
        a, b = rows(V, t), rows(Vt, t)
        if not same(a, b):
            a, b = a.align(b)
            diff = a.index[~((a.isna() & b.isna()) | np.isclose(a.fillna(0), b.fillna(0)))]
            bad.append((t.date(), list(diff)[:6]))
    n_v6 = sum(1 for k in rows(V, dates[0]).index if k.startswith(("v6f", "fam")))
    print(f"[1] truncation test, {len(dates)} dates, {len(rows(V, dates[0]))} values each ({n_v6} v6 values): {'PASS' if not bad else 'FAIL'}")
    for x in bad: print("   ", x)
    fails = 0
    for p in (V6_DEFAULT, P_ALT):
        base = run(raw, p)
        for t in [pd.Timestamp(x) for x in ["2017-12-10", "2019-07-01", "2021-04-10", "2021-11-01", "2024-03-01", "2025-09-30"]]:
            alt = run(perturb(raw, t), p)
            db = {k: v for k, v in base["decisions"].items() if k <= t}
            da = {k: v for k, v in alt["decisions"].items() if k <= t}
            n = int((base["dates"] <= t).sum())
            ok = db == da and np.allclose(base["values"][:n], alt["values"][:n])
            fails += not ok
            print(f"[2] perturb after {t.date()}: {len(db)} decisions identical={db == da}, values identical="
                  f"{np.allclose(base['values'][:n], alt['values'][:n])}, future changed={base['values'][-1] != alt['values'][-1]}")
    ok = not bad and fails == 0
    print("ALL V6 LOOKAHEAD TESTS PASS" if ok else "V6 LOOKAHEAD TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
