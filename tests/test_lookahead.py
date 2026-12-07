"""Lookahead (future-leak) tests. Run: python3 tests/test_lookahead.py

1. Truncation test: features computed from a panel built with ONLY data published by date t
   must equal the full-history features on date t (for many t).
2. Perturbation test: scramble every price/indicator AFTER date t, rerun the whole backtest;
   every decision made on or before t, and every account value up to t, must be identical.
3. Canary: a deliberately leaky feature (uses tomorrow's price) MUST be caught by test 1,
   proving the test can detect leaks.
"""
import sys, copy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import pandas as pd
from data import load_raw, build_panel
from features import compute_features
from engine import Engine
from strategy import WeightedStrategy, DEFAULT, SMATrend
import config as C

rng = np.random.default_rng(7)


def feats_row(F, t):
    row = F["mkt"].loc[t].to_dict()
    for f, df in F["alt"].items():
        for a, v in df.loc[t].items():
            row[f"{f}:{a}"] = v
    return pd.Series(row)


def same(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return bool(np.all((np.isnan(a) & np.isnan(b)) | np.isclose(a, b, rtol=1e-9, atol=1e-12)))


def test_truncation(raw, F_full, dates, leaky=False):
    bad = []
    for t in dates:
        Pt = build_panel(raw, asof=t)
        Ft = compute_features(Pt)
        if leaky:
            Ft["mkt"]["mom30"] = Pt["close"]["BTC"].shift(-1) / Pt["close"]["BTC"]
            F_full = copy.deepcopy(F_full)
        a, b = feats_row(F_full, t), feats_row(Ft, t)
        if not same(a.values, b.values):
            diff = a.index[~((a.isna() & b.isna()) | np.isclose(a.fillna(0), b.fillna(0)))]
            bad.append((t, list(diff)[:5]))
    return bad


def perturb_raw(raw, t):
    r = copy.deepcopy(raw)
    def scr(s):
        s = s.copy(); m = s.index > t
        s[m] = s[m] * np.exp(rng.normal(0, 0.3, m.sum()))
        return s
    for a, df in r["px"].items():
        m = df.index > t
        k = np.exp(np.cumsum(rng.normal(0, 0.08, m.sum())))
        for col in ["open", "high", "low", "close", "volume"]:
            df.loc[m, col] = df.loc[m, col] * k
    for key in ["fng", "mvrv", "funding_btc", "dgs10", "dtb3", "ex_in", "ex_out", "ex_sply", "taker_ratio"]:
        r[key] = scr(r[key])
    return r


def run_bt(raw, start):
    P = build_panel(raw)
    F = compute_features(P)
    E = Engine(P)
    p = dict(DEFAULT, w_mom30=0.4, w_rates=0.3, band=0.05, smooth=3, cooldown=3, min_agree=1)
    res = E.run(WeightedStrategy(F, E.assets, [(start, p)], P["index"]), start)
    res2 = E.run(SMATrend(F), start)
    return res, res2


def main():
    raw = load_raw()
    P = build_panel(raw)
    F = compute_features(P)
    idx = P["index"]
    pool = idx[(idx >= "2016-06-01") & (idx <= idx[-2])]
    dates = list(pool[rng.choice(len(pool), 30, replace=False)]) + \
        [pd.Timestamp(x) for x in ["2018-02-01", "2018-02-02", "2019-05-01", "2019-05-02", "2021-06-17", str(idx[-2].date())]]
    bad = test_truncation(raw, F, dates)
    print(f"[1] truncation test on {len(dates)} dates: {'PASS' if not bad else 'FAIL'}")
    for b in bad: print("   ", b)
    canary = test_truncation(raw, F, dates[:5], leaky=True)
    print(f"[3] canary leak detected on {len(canary)}/5 dates: {'PASS' if len(canary) == 5 else 'FAIL'}")

    start = C.BT_START
    base, base_sma = run_bt(raw, start)
    fails = 0
    tests = [pd.Timestamp(x) for x in ["2018-06-15", "2019-11-03", "2020-03-12", "2021-05-19", "2022-06-18", "2024-03-14", "2025-10-10"]]
    for t in tests:
        alt, alt_sma = run_bt(perturb_raw(raw, t), start)
        for b, a, nm in [(base, alt, "weighted"), (base_sma, alt_sma, "sma")]:
            db = {k: v for k, v in b["decisions"].items() if k <= t}
            da = {k: v for k, v in a["decisions"].items() if k <= t}
            n = int((b["dates"] <= t).sum())
            ok = db == da and np.allclose(b["values"][:n], a["values"][:n])
            later_changed = b["values"][-1] != a["values"][-1]
            if not ok: fails += 1
            print(f"[2] perturb after {t.date()} ({nm}): {len(db)} decisions <= t identical={db == da}, "
                  f"values identical={np.allclose(b['values'][:n], a['values'][:n])}, future actually changed={later_changed}")
    ok_all = (not bad) and len(canary) == 5 and fails == 0
    print("ALL LOOKAHEAD TESTS PASS" if ok_all else "LOOKAHEAD TESTS FAILED")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
