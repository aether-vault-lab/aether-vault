"""AV Auditor tests (added 2026-11-26). Run: python3 tests/test_audit_v5.py
Read-only: imports model code from src/, never writes to src/, history/ or results/.

A. Harness validity (v5): a deliberately leaky signal MUST be caught by the truncation check, and a
   harmless (causal) change of the same shape MUST NOT be flagged.
B. v4 canary validity: shows whether tests/test_lookahead.py's canary [3] can tell a leak from a
   harmless change (if it flags the harmless one too, the canary proves nothing).
C. End-to-end truncation of DECISIONS for the reported sample model (results/v5/sample_run_2020_model.json):
   run the engine on a panel built only from data up to t; every decision and account value before t
   must equal the full-data run.  Done for the Coinbase panel and the 'early' (Binance.US) panel.
D. Perturbation of EVERY Coin Metrics cycle column (incl. FeeTotNtv, SplyCur, HashRate, which the
   existing v5 test leaves untouched) on the 'early' panel (the existing test covers only the cb panel).
E. Walk-forward selection causality: the top-k parameter pick for year y computed from full-data runs
   (snapshot at y-1 Dec 31) must equal the pick computed from runs on data truncated at y-1 Dec 31.
F. Universe hindsight (survivorship/selection): the 'early' panel adds Binance.US history only for coins
   that are in TODAY's Coinbase product list. Counts coin-days a 2019-2021 decision-maker could not
   have known to include. Reported as FAIL if > 0 (a known design bias, not a code bug).
G. Stale/zombie candles: zero-volume, flat (O=H=L=C) Coinbase candles that the panel treats as 'traded'.
   Reported as FAIL if any exist inside the backtest window.
"""
import sys, copy, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np
import pandas as pd
from data_v5 import load_raw_v5, build_panel_v5, UNIV
from strategy_v5 import compute_v5, CycleAltStrategy, V5_DEFAULT
from engine import Engine
from optimize import objective

rng = np.random.default_rng(2026)
RESULTS = {}


def same(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return bool(np.all((np.isnan(a) & np.isnan(b)) | np.isclose(a, b, rtol=1e-9, atol=1e-12)))


def sig_rows(V, t):
    return pd.concat([V["sig"].loc[t], V["top"].loc[t].add_prefix("top:"), V["bot"].loc[t].add_prefix("bot:")]).astype(float)


def report(name, ok, detail=""):
    RESULTS[name] = ok
    print(f"[{name}] {'PASS' if ok else 'FAIL'} {detail}", flush=True)


# ---------------- A ----------------
def test_A(raw, V, dates):
    def leaky(Vx, P):   # tomorrow's close leaks into today's Mayer multiple
        Vx = dict(Vx); s = Vx["sig"].copy()
        s["mayer"] = P["close"]["BTC"].shift(-1) / P["close"]["BTC"].rolling(200).mean(); Vx["sig"] = s; return Vx
    def harmless(Vx, P):  # yesterday's close: causal, same shape
        Vx = dict(Vx); s = Vx["sig"].copy()
        s["mayer"] = P["close"]["BTC"].shift(1) / P["close"]["BTC"].rolling(200).mean(); Vx["sig"] = s; return Vx
    Pf = build_panel_v5(raw)
    caught = cleared = 0
    for t in dates:
        Pt = build_panel_v5(raw, asof=t); Vt = compute_v5(Pt)
        caught += not same(sig_rows(leaky(V, Pf), t), sig_rows(leaky(Vt, Pt), t))
        cleared += same(sig_rows(harmless(V, Pf), t), sig_rows(harmless(Vt, Pt), t))
    report("A harness catches leak / clears causal change", caught == len(dates) and cleared == len(dates),
           f"leak caught {caught}/{len(dates)}, causal change cleared {cleared}/{len(dates)}")


# ---------------- B ----------------
def test_B():
    sys.path.insert(0, str(ROOT / "tests"))
    from data import load_raw, build_panel
    from features import compute_features
    import test_lookahead as T4
    raw = load_raw(); P = build_panel(raw); F = compute_features(P)
    dates = [pd.Timestamp(x) for x in ["2018-06-01", "2019-09-01", "2021-02-01", "2023-05-01", "2025-01-15"]]
    flagged = 0
    for t in dates:
        Pt = build_panel(raw, asof=t); Ft = compute_features(Pt)
        # harmless causal replacement applied ONLY to the truncated side, exactly like canary [3] does
        Ft["mkt"]["mom30"] = Pt["close"]["BTC"].shift(1) / Pt["close"]["BTC"]
        flagged += not same(T4.feats_row(F, t).values, T4.feats_row(Ft, t).values)
    report("B v4 canary is discriminating", flagged == 0,
           f"a NON-leaky change is flagged on {flagged}/{len(dates)} dates by the v4 canary method "
           f"(=> canary [3] would 'detect' any change, leaky or not)")


# ---------------- C ----------------
def load_sched():
    m = json.loads((ROOT / "results/v5/sample_run_2020_model.json").read_text())
    return [(s, p) for s, p in m["schedule"]], m


def run(P, sched, start):
    V = compute_v5(P); E = Engine(P)
    return E.run(CycleAltStrategy(V, E.assets, sched, P["index"]), start)


def cmp_prefix(full, part, t):
    df = {k: v for k, v in full["decisions"].items() if k < t}
    dp = {k: v for k, v in part["decisions"].items() if k < t}
    n = int((full["dates"] <= t).sum())
    return df == dp, bool(np.allclose(full["values"][:n], part["values"][:n])), len(df)


def test_C(raw_cb, raw_early):
    sched, m = load_sched()
    alt_sched = [(s, dict(p, alt_max=0.2)) for s, p in sched]   # also exercise the alt layer
    for label, raw in (("cb", raw_cb), ("early", raw_early)):
        for nm, sc in (("sample model", sched), ("sample model + alts 0.2", alt_sched)):
            full = run(build_panel_v5(raw), sc, "2020-01-01")
            bad = []
            for t in [pd.Timestamp(x) for x in ["2020-06-30", "2021-01-08", "2021-01-10", "2021-11-08", "2022-06-19", "2022-06-21", "2024-03-14", "2025-10-06"]]:
                part = run(build_panel_v5(raw, asof=t), sc, "2020-01-01")
                okd, okv, nd = cmp_prefix(full, part, t)
                if not (okd and okv):
                    bad.append((str(t.date()), okd, okv, nd))
            report(f"C decision truncation [{label}] {nm}", not bad, f"failures: {bad}" if bad else "8 cut dates identical")


# ---------------- D ----------------
def perturb_all(raw, t):
    r = copy.deepcopy(raw)
    for a, df in r["px"].items():
        msk = df.index > t
        if msk.sum() == 0: continue
        k = np.exp(np.cumsum(rng.normal(0, 0.08, msk.sum())))
        for c in ["open", "high", "low", "close", "volume"]:
            df[c] = df[c].astype(float); df.loc[msk, c] = df.loc[msk, c] * k
    cm = r["cm_cycle"]; msk = cm.index > t
    for c in cm.columns:
        if pd.api.types.is_numeric_dtype(cm[c]):
            cm[c] = cm[c].astype(float); cm.loc[msk, c] = cm.loc[msk, c] * np.exp(rng.normal(0, 0.3, msk.sum()))
    for key in ["fng", "funding_btc", "ex_sply", "dtb3", "mvrv", "dgs10", "ex_in", "ex_out", "taker_ratio"]:
        if key in r:
            s = r[key].astype(float).copy(); mm = s.index > t
            s[mm] = s[mm] * np.exp(rng.normal(0, 0.3, mm.sum())); r[key] = s
    return r


def test_D(raw_early):
    sched, _ = load_sched()
    sc = [(s, dict(p, alt_max=0.2)) for s, p in sched]
    base = run(build_panel_v5(raw_early), sc, "2020-01-01")
    bad, changed = [], 0
    for t in [pd.Timestamp(x) for x in ["2020-09-01", "2021-01-08", "2022-06-19", "2024-11-01"]]:
        alt = run(build_panel_v5(perturb_all(raw_early, t)), sc, "2020-01-01")
        # decisions made at the close of day <= t, and account values through the close of t
        okd = ({k: v for k, v in base["decisions"].items() if k <= t} == {k: v for k, v in alt["decisions"].items() if k <= t})
        n = int((base["dates"] <= t).sum()); okv = bool(np.allclose(base["values"][:n], alt["values"][:n]))
        changed += base["values"][-1] != alt["values"][-1]
        if not (okd and okv): bad.append((str(t.date()), okd, okv))
    report("D perturb ALL columns, early panel", not bad and changed == 4,
           f"failures {bad}; future actually changed in {changed}/4")


# ---------------- E ----------------
def test_E(raw_cb):
    import run_v5 as S   # module import only defines functions (main() is guarded); it does not write files
    params = [dict(p, alt_max=0.0) for p in S.sample(24, 42)]
    Pf = build_panel_v5(raw_cb); Vf = compute_v5(Pf); Ef = Engine(Pf)
    cuts = [pd.Timestamp("2019-12-31"), pd.Timestamp("2021-12-31")]
    full = [Ef.run(CycleAltStrategy(Vf, Ef.assets, [("2016-03-01", p)], Ef.dates), "2016-03-01",
                   snapshots=cuts, record=False)["snapshots"] for p in params]
    bad = []
    for cut in cuts:
        Pt = build_panel_v5(raw_cb, asof=cut); Vt = compute_v5(Pt); Et = Engine(Pt)
        o_full, o_trunc = [], []
        for j, p in enumerate(params):
            s = full[j][cut]; o_full.append(objective(s["after_tax"], s["years"], s["trades"], s["maxdd"]))
            r = Et.run(CycleAltStrategy(Vt, Et.assets, [("2016-03-01", p)], Et.dates), "2016-03-01", record=False)
            yrs = (r["dates"][-1] - r["dates"][0]).days / 365.25 + 1 / 365.25
            o_trunc.append(objective(r["after_tax_value"], yrs, r["trades"], r["maxdd"]))
        tf, tt = list(np.argsort(-np.array(o_full))[:10]), list(np.argsort(-np.array(o_trunc))[:10])
        if tf != tt or not np.allclose(o_full, o_trunc, rtol=1e-6):
            bad.append((str(cut.date()), tf[:5], tt[:5], float(np.max(np.abs(np.array(o_full) - np.array(o_trunc))))))
    report("E walk-forward pick uses only pre-cut data", not bad, f"failures {bad}" if bad else "top-10 identical at 2 cuts (24 params)")


# ---------------- F ----------------
def test_F(raw_early):
    n_days, coins, examples = 0, 0, []
    for b, df in raw_early["px"].items():
        if "src" not in df.columns: continue
        bu = df[df["src"] == "binanceus"]
        if len(bu):
            coins += 1; n_days += len(bu)
            cb_first = df[df["src"] == "coinbase"].index.min()
            examples.append((b, str(bu.index.min().date()), str(cb_first.date()), len(bu)))
    examples.sort(key=lambda x: -x[3])
    report("F early universe decidable at the time", n_days == 0,
           f"{coins} coins get {n_days} Binance.US coin-days before their Coinbase listing, selected because they "
           f"are on TODAY's Coinbase list (fetch_v5.py:78-83, data_v5.py:23-28); Binance.US coins never listed on "
           f"Coinbase are excluded. Largest: {examples[:6]}")


# ---------------- G ----------------
def test_G(raw_cb):
    P = build_panel_v5(raw_cb)
    tot, coins, ex = 0, 0, []
    for b, df in raw_cb["px"].items():
        z = df[(df["volume"] <= 0) & (df["open"] == df["close"]) & (df["high"] == df["low"]) & (df.index >= "2016-03-01")]
        if len(z):
            tr = P["traded"][b].reindex(z.index).fillna(False)
            n = int(tr.sum())
            if n:
                tot += n; coins += 1; ex.append((b, str(z.index.min().date()), str(z.index.max().date()), n))
    ex.sort(key=lambda x: -x[3])
    report("G no stale zero-volume candles treated as traded", tot == 0,
           f"{tot} zero-volume flat candle-days in {coins} coins count as 'traded' (data_v5.py:52); e.g. {ex[:5]}")


def main():
    raw_cb = load_raw_v5(early=False); raw_early = load_raw_v5(early=True)
    V = compute_v5(build_panel_v5(raw_cb))
    idx = V["sig"].index
    pool = idx[(idx >= "2016-06-01") & (idx <= idx[-2])]
    dates = list(pool[rng.choice(len(pool), 6, replace=False)]) + [idx[-2]]
    test_A(raw_cb, V, dates)
    test_B()
    test_C(raw_cb, raw_early)
    test_D(raw_early)
    test_E(raw_cb)
    test_F(raw_early)
    test_G(raw_cb)
    n_fail = sum(not v for v in RESULTS.values())
    print(f"AUDIT TESTS: {len(RESULTS) - n_fail} pass, {n_fail} fail")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
