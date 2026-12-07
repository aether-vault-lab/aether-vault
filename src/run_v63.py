"""Aether Vault v6.3 runner (PREREGISTRATION_r4.md = r3 + declared re-entry variants E0/E1/E2). DO NOT run on real data before
the CODE FROZEN manifest record exists and the pre-conditions (tests/test_lookahead_v63.py) pass.

  python3 src/run_v63.py                         real run -> results/v6/v6.3/   (verifies the manifest first; aborts on mismatch)
  python3 src/run_v63.py --synthetic 7 --out DIR synthetic panel (tests only; never a result)
  ... --scramble-labels                          T9: hindsight labels scrambled (decisions must not change)

Hindsight labels (zigzag tops/bottoms) are used ONLY for grading/placebo windows, never for selection."""
from __future__ import annotations
import argparse, hashlib, json, math, sys, time
import multiprocessing as mp
from pathlib import Path
import numpy as np
import pandas as pd
from statistics import NormalDist


class norm:                      # scipy-free normal cdf/ppf
    cdf = staticmethod(NormalDist().cdf)
    ppf = staticmethod(NormalDist().inv_cdf)


def skew(x):
    x = np.asarray(x, float); m = x.mean(); s = x.std()
    return float(((x - m) ** 3).mean() / s ** 3)


def kurtosis(x, fisher=False):
    x = np.asarray(x, float); m = x.mean(); s = x.std()
    k = float(((x - m) ** 4).mean() / s ** 4)
    return k - 3 if fisher else k

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C
from engine import Engine, lot_frames
from optimize import objective
from strategy import BuyHold
from strategy_v61 import LevelFollower
from cycle import zigzag
from data_v63 import load_raw_v63, build_panel_v63, LAGS_V63, ROOT, HIST
from signals_v63 import features, votes, share, mech
from strategy_v63 import level_path, START, HARD, MAX_CHANGES_365
import verify_manifest_v63 as VM

# ------------------------------------------------------------------ pre-registered constants
SEEDS = [42, 1, 2]
WF_FIRST = 2019
TRAIN_END, VAL_START, VAL_END, HOLD_START = "2021-12-31", "2022-01-01", "2023-12-31", "2024-01-01"
CYCLES = {"C2": ("2016-03-01", "2018-12-15"), "C3": ("2018-12-15", "2022-11-09"), "C4": ("2022-11-09", None)}
G1_WIN = {"C3": ("2019-01-01", "2022-11-09"), "C4": ("2022-11-09", None)}
N_TRIALS = 46_654                    # v4 27,000; v5 4,800; v6.0 1,200; v6.1 6,096 + 272; v6.2 7,200; v6.3 r4 86 (r2/r3 grids never run on real data)
SR_SD_FLOOR_YR = 0.235               # addendum C5: pinned constant (v5 candidate pool, audits/v6_gates_output-2026-11-26.txt)
DRIFT_COLS = ["CapMVRVCur", "HashRate", "IssTotUSD", "PriceUSD", "CapMrktCurUSD", "FeeTotNtv"]
DRIFT_SIGMA, DRIFT_ANCHOR = 0.0005, "2023-12-31"
PLACEBO_DRAWS = 200
EG = 0.5772156649
PRECONDITION_LOGS = ["tests/logs/test_lookahead_v63.log", "tests/logs/test_paper_log_v63.log"]


VARIANTS = ("E0", "E1", "E2")            # r4: sell-phase re-entry variants; E0 = pre-declared control (bottoms only)


def grid():
    """The 86 pre-registered configurations (r4), in tie-break order. Returns [(rule, name, cfg, fitted_choices)].
    Order: within each rule the re-entry variant is the OUTER loop (E0 first, then E1 [R4: E1 a, b, c], then E2), the r3
    order of the other choices inside it. Ties in any argmax go to the lowest index, i.e. to the control E0 first."""
    out = []
    buys_def = {"leg3": {"kind": "vote", "k": 0.50, "W": None}, "leg4": {"set": "B", "gate_k": 0.50}}
    var3 = [("E0", "a"), ("E1", "a"), ("E2", "a")]
    var4 = [("E0", "a"), ("E1", "a"), ("E1", "b"), ("E1", "c"), ("E2", "a")]
    vn = lambda v, re: v + (re if v == "E1" else "")
    for v, re in var3:
        for kt in (0.375, 0.50):
            for s2 in ("A", "B"):
                out.append(("R1", f"R1 k_top={kt} set2={s2} var={vn(v, re)}", dict(leg1={"k": kt, "W": None}, leg2={"set": s2, "gate_k": kt}, reentry=re, variant=v, **buys_def), 3))
    for v, re in var3:
        for kb in (0.375, 0.50):
            for s4 in ("A", "B"):
                out.append(("R2", f"R2 k_bot={kb} set4={s4} var={vn(v, re)}", dict(leg1={"k": 0.50, "W": None}, leg2={"set": "A", "gate_k": 0.50}, reentry=re, variant=v,
                                                                               leg3={"kind": "vote", "k": kb, "W": None}, leg4={"set": s4, "gate_k": kb}), 3))
    for v, re in var3:
        for kt in (0.375, 0.50):
            for kb in (0.375, 0.50):
                for W in (30, 90):
                    out.append(("R3", f"R3 k_top={kt} k_bot={kb} W={W} var={vn(v, re)}", dict(leg1={"k": kt, "W": W}, leg2={"set": "A", "gate_k": kt}, reentry=re, variant=v,
                                                                                         leg3={"kind": "vote", "k": kb, "W": W}, leg4={"set": "B", "gate_k": kb}), 4))
    for v, re in var4:
        for s2 in ("A", "B"):
            for s4 in ("A", "B"):
                out.append(("R4", f"R4 set2={s2} set4={s4} var={vn(v, re)}", dict(leg1=None, leg2={"set": s2, "gate_k": None}, reentry=re, variant=v,
                                                                              leg3={"kind": "bands"}, leg4={"set": s4, "gate_k": None}), 3))
    for v, re in var3:
        for arm in ("A", "B", "C"):
            for brk in ("i", "ii"):
                out.append(("R5", f"R5 arm={arm} break={brk} var={vn(v, re)}", dict(leg1=None, leg2={"single": True, "arm": arm, "brk": brk}, reentry=re, variant=v, **buys_def), 3))
    return out


NG = 86                                  # len(grid()); asserted in tests (T10) and in run_all
FIXED = {"P1": "R4 set2=A set4=B var=E1a", "P2": "R1 k_top=0.5 set2=A var=E1a", "P3": "R5 arm=C break=i var=E1a"}
CONTROLS = {"P1_E0": "R4 set2=A set4=B var=E0", "P2_E0": "R1 k_top=0.5 set2=A var=E0", "P3_E0": "R5 arm=C break=i var=E0"}   # r4 pre-declared E0 controls (report-only)
_G = {}


# ------------------------------------------------------------------ helpers
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def prepare(raw):
    P = build_panel_v63(raw)
    F = features(P); V = votes(F)
    SH = {s: share(V[s])[0] for s in V}
    return P, F, V, SH, mech(F)


def paths(cfgs, M, SH, idx):
    return [level_path(c, M, SH, idx) for c in cfgs]


def sell_phase_stats(G, M, SH, idx):
    """r4 (R4-8, interim memo 7.2): per grid point, days spent in each campaign phase and exposure forgone in sell
    phases = sum over pre-/post-peak days of max(B0 - target, 0) (exposure-days below the campaign's starting level).
    Paths and state only (no valuation)."""
    rows = []
    for g in G:
        dg = {}
        T, ev = level_path(g[2], M, SH, idx, diag=dg)
        ph = dg["phase_start"]; sellm = (ph == 1) | (ph == 2)
        run_, best = 0, 0
        for x in sellm:
            run_ = run_ + 1 if x else 0; best = max(best, run_)
        txt = " ".join(ev.values())
        rows.append({"rule": g[0], "grid": g[1], "variant": g[2]["variant"], "days_pre_peak": int((ph == 1).sum()), "days_post_peak": int((ph == 2).sum()),
                     "days_buy_phase": int((ph == 3).sum()), "longest_sell_phase_days": best,
                     "forgone_exposure_days": round(float(np.nansum(np.where(sellm, np.maximum(dg["b0_start"] - T, 0.0), 0.0))), 3),
                     "campaigns": int(dg["campaign"].max()), "timeouts": txt.count("CAMPAIGN TIMEOUT"),
                     "false_top_closes": txt.count("closed as a false top"), "reentry_uses": txt.count("LEG FTR")})
    return pd.DataFrame(rows)


def follower(E, T, ev, delay=0):
    if delay:
        T = np.r_[T[:delay], T[:-delay]]; ev = {i + delay: r for i, r in ev.items() if i + delay < len(T)}
    return LevelFollower(E.assets, T, ev, ltdefer=0, max_per_year=MAX_CHANGES_365)


def _run(args):
    k, start, end, snaps, record, delay = args
    E, PTH = _G["E"], _G["PTH"]
    T, ev = PTH[k]
    return E.run(follower(E, T, ev, delay), start, end, snapshots=snaps, record=record)


def prun(jobs, procs=6):
    with mp.get_context("fork").Pool(procs) as pool:
        return pool.map(_run, jobs, chunksize=4)


def at(r, d):
    d = pd.Timestamp(d)
    if d <= r["dates"][0]:
        return r["start_cash"]
    ks = [x for x in r["snapshots"] if x <= d]
    return r["snapshots"][max(ks)]["after_tax"] if ks else r["start_cash"]


def obj_snap(r, d):
    s = r["snapshots"][max(x for x in r["snapshots"] if x <= pd.Timestamp(d))]
    return objective(after_tax=s["after_tax"], years=s["years"], trades=s["trades"], maxdd=s["maxdd"])


def obj_final(r):
    yrs = (r["dates"][-1] - r["dates"][0]).days / 365.25
    return objective(after_tax=r["after_tax_value"], years=yrs, trades=r["trades"], maxdd=r["maxdd"])


def cagr(r):
    yrs = (r["dates"][-1] - r["dates"][0]).days / 365.25
    return (r["after_tax_value"] / r["start_cash"]) ** (1 / yrs) - 1


def strat_trades(r, a=None, b=None):
    a = pd.Timestamp(a) if a else r["dates"][0] - pd.Timedelta(days=1)
    b = pd.Timestamp(b) if b else r["dates"][-1]
    return [t for t in r["trade_log"] if a < t[0] <= b and t[6] != "tax" and not str(t[6]).startswith("initial")]


def chain(schedule, PTH, n):
    """schedule [(year_start, k)] -> chained target + events; each grid point keeps its own continuous state."""
    T, EV, sw = np.ones(n), {}, []
    dates = _G["E"].dates
    for j, (s, k) in enumerate(schedule):
        i0 = dates.searchsorted(pd.Timestamp(s)); i1 = dates.searchsorted(pd.Timestamp(schedule[j + 1][0])) if j + 1 < len(schedule) else n
        Tk, evk = PTH[k]
        if j == 0:
            T[:i0] = Tk[:i0]
        T[i0:i1] = Tk[i0:i1]
        EV.update({i: r for i, r in evk.items() if i0 <= i < i1})
        if j > 0 and i0 < n:
            prev_k = schedule[j - 1][1]
            old, new = PTH[prev_k][0][i0 - 1], Tk[i0]
            sw.append({"date": str(dates[i0].date()), "old_grid": prev_k, "new_grid": k, "old_target": round(float(old), 4), "new_target": round(float(new), 4)})
            if abs(new - old) > 1e-9:
                EV[i0] = (EV.get(i0, "") + "; " if i0 in EV else "") + f"[REFIT SWITCH] grid {prev_k}->{k}"
    return T, EV, sw


def dsr(active, var_trials_daily):
    sr = active.mean() / active.std(ddof=1) if active.std() > 0 else 0.0
    var = max(var_trials_daily, (SR_SD_FLOOR_YR / math.sqrt(365)) ** 2)
    sr0 = math.sqrt(var) * ((1 - EG) * norm.ppf(1 - 1 / N_TRIALS) + EG * norm.ppf(1 - 1 / (N_TRIALS * math.e)))
    T = len(active); g, k = float(skew(active)), float(kurtosis(active, fisher=False))
    den = math.sqrt(max(1 - g * sr + (k - 1) / 4 * sr * sr, 1e-12))
    return {"active_sr_yr": sr * math.sqrt(365), "sr0_yr": sr0 * math.sqrt(365), "var_floor_sd_yr": SR_SD_FLOOR_YR,
            "trial_sd_yr": math.sqrt(var_trials_daily * 365), "N": N_TRIALS, "T": T,
            "DSR": float(norm.cdf((sr - sr0) * math.sqrt(T - 1) / den)),
            "DSR_Nconfigs_info_only": float(norm.cdf((sr - math.sqrt(var) * ((1 - EG) * norm.ppf(1 - 1 / NG) + EG * norm.ppf(1 - 1 / (NG * math.e)))) * math.sqrt(T - 1) / den))}


def at_series(r):
    return pd.Series({d: s["after_tax"] for d, s in r["snapshots"].items()}).sort_index()


def active_ret(r, bh):
    a, b = at_series(r), at_series(bh)
    j = a.index.intersection(b.index)
    return (a[j].pct_change() - b[j].pct_change()).dropna()


def drift_raw(raw, seed):
    rng = np.random.default_rng(seed)
    r2 = dict(raw); cm = raw["cm"].copy()
    k = cm.index.get_indexer([pd.Timestamp(DRIFT_ANCHOR)], method="nearest")[0]
    md = 0.0
    for c in DRIFT_COLS:
        d = np.exp(np.cumsum(rng.normal(0, DRIFT_SIGMA, len(cm)))); d = d / d[k]
        cm[c] = cm[c] * d; md = max(md, float(np.nanmax(np.abs(d[cm.index >= "2015-01-01"] - 1))))
    r2["cm"] = cm
    return r2, md


def scaled_run_raw(raw, f, a="2020-03-12", b="2021-04-13"):
    """Researcher property test: log returns between a and b multiplied by f, rest of the path kept (shifted)."""
    r2 = dict(raw); btc = raw["btc"].copy()
    lc = np.log(btc["close"])
    ret = lc.diff().fillna(0)
    m = (btc.index > a) & (btc.index <= b)
    ret[m] = ret[m] * f
    newlc = lc.iloc[0] + ret.cumsum()
    fac = np.exp(newlc - lc)
    for c in ("open", "high", "low", "close"):
        btc[c] = btc[c] * fac
    r2["btc"] = btc
    cm = raw["cm"].copy()
    fc = fac.reindex(cm.index).ffill().fillna(1.0)
    for c in ("PriceUSD", "CapMrktCurUSD", "CapMVRVCur"):
        cm[c] = cm[c] * fc
    r2["cm"] = cm
    return r2


def hindsight(E, scramble=None):
    cb = pd.Series(E.close_v[:, 0], index=E.dates)
    ev = [e for e in zigzag(cb[cb.index >= START], 0.5, 1.0) if "unconfirmed" not in e[2]]
    if scramble is not None:
        rng = np.random.default_rng(scramble)
        ev = [(d + pd.Timedelta(days=int(rng.integers(-400, 400))), p * float(rng.uniform(0.5, 1.5)), k, m) for d, p, k, m in ev]
    return ev


def _qty_before(r, d):
    """BTC quantity held at the start of day d (before that day's trades), from the trade log."""
    q = 0.0
    for t in r["trade_log"]:
        if t[0] >= d:
            break
        if t[1] == "BTC":
            q += t[3] if t[2] == "BUY" else -t[3]
    return max(q, 0.0)


def owner_scores(r, events, label):
    """r2 sec 11. Sell campaign of a top = BTC sells within [top - 365 d, top + 365 d]; B0 = BTC quantity held before the
    first of them; % of B0 sold at >= 0.90x / 0.80x the top price. Buy campaign of a bottom = BTC buys within
    [bottom - 365 d, bottom + 365 d]; C0 = cash before the first of them; % of C0 re-bought at <= 1.10x / 1.20x."""
    rows = []
    vals = pd.Series(r["values"], index=r["dates"])
    px = pd.Series(_G["E"].close_v[:, 0], index=_G["E"].dates)
    for d, epx, kind, _ in events:
        if d < r["dates"][0] or d > r["dates"][-1]:
            continue
        lo, hi = max(d - pd.Timedelta(days=365), r["dates"][0]), d + pd.Timedelta(days=365)
        side = "SELL" if kind == "top" else "BUY"
        tr = [t for t in strat_trades(r) if t[1] == "BTC" and t[2] == side and lo <= t[0] <= hi]
        f10 = f20 = 0.0
        if tr:
            d0 = tr[0][0]
            if side == "SELL":
                B0 = _qty_before(r, d0)
                f10 = sum(t[3] for t in tr if t[4] >= 0.9 * epx) / B0 if B0 else 0
                f20 = sum(t[3] for t in tr if t[4] >= 0.8 * epx) / B0 if B0 else 0
            else:
                pv = vals[vals.index < d0]
                V0 = float(pv.iloc[-1]) if len(pv) else r["start_cash"]
                C0 = V0 - _qty_before(r, d0) * float(px[px.index < d0].iloc[-1])
                f10 = sum(abs(t[5]) for t in tr if t[4] <= 1.1 * epx) / C0 if C0 > 1 else 0
                f20 = sum(abs(t[5]) for t in tr if t[4] <= 1.2 * epx) / C0 if C0 > 1 else 0
        q = sum(t[3] for t in tr)
        rows.append({"model": label, "event": kind, "event_date": str(d.date()), "event_price": round(epx, 2), "window": f"{lo.date()}..{hi.date()}",
                     "trades": len(tr), "pct_within_10pct": round(100 * f10, 1), "pct_within_20pct": round(100 * f20, 1),
                     "avg_price_vs_event": round(sum(t[3] * t[4] for t in tr) / q / epx, 3) if q else None,
                     "lead_lag_days": ";".join(str((t[0] - d).days) for t in tr)})
    return rows


def btc_count(r, d):
    px = pd.Series(_G["E"].close_v[:, 0], index=_G["E"].dates)
    return at(r, d) / float(px[px.index <= pd.Timestamp(d)].iloc[-1])


def false_alarms(r, label):
    """r2 sec 11. Sell tranche: false alarm if ATHpx makes a new high within 365 d after it. Buy tranche: false alarm if a
    close < 0.80 x its fill price occurs within 365 d after it. BTC cost (implementation choice, addendum C): BTC-count
    difference vs doing the same trade at the close 365 d later (sell: q - proceeds/close_{d+365}; buy: usd/close_{d+365} - q);
    positive = the tranche cost BTC. NaN if d + 365 is after the data end."""
    E = _G["E"]; px = pd.Series(E.close_v[:, 0], index=E.dates); ath = _G["F"]["ATHpx"]
    rows = []
    for t in strat_trades(r):
        if t[1] != "BTC":
            continue
        d, side, q, price, usd = t[0], t[2], t[3], t[4], abs(t[5])
        w = (px.index > d) & (px.index <= d + pd.Timedelta(days=365))
        fa = bool((ath[w] > ath[ath.index <= d].iloc[-1]).any()) if side == "SELL" else bool((px[w] < 0.8 * price).any())
        later = d + pd.Timedelta(days=365)
        cost = None
        if later <= E.dates[-1]:
            pl = float(px[px.index <= later].iloc[-1])
            cost = (q - usd / pl) if side == "SELL" else (usd / pl - q)
        cyc = next((c for c, (s0, e0) in CYCLES.items() if pd.Timestamp(s0) <= d < pd.Timestamp(e0 or "2100-01-01")), "")
        rows.append({"model": label, "cycle": cyc, "date": str(d.date()), "side": side, "price": round(price, 2), "usd": round(usd, 2),
                     "btc": round(q, 8), "false_alarm": fa, "btc_cost_vs_365d_later": None if cost is None else round(cost, 8), "reason": t[6]})
    return rows


def trade_table(res):
    rows = []
    for d, a, side, q, px, cf, reason, fee, gst, glt in res["trade_log"]:
        rows.append({"date": d.date(), "asset": a, "action": side, "quantity": q, "price": px, "usd_amount": abs(cf),
                     "fees_and_slippage": fee, "realized_gain_short_term": gst, "realized_gain_long_term": glt,
                     "est_tax_on_trade_before_netting": gst * C.ST_RATE + glt * C.LT_RATE, "reason_signals": reason})
    for d, yr, paid in res["tax_log"]:
        rows.append({"date": d.date(), "asset": "USD", "action": "TAX PAYMENT", "usd_amount": paid, "reason_signals": f"tax year {yr}"})
    return pd.DataFrame(rows)


def save_run(r, name, out):
    trade_table(r).to_csv(out / "trades" / f"trades_{name}.csv", index=False)
    a, b = lot_frames(r)
    a.to_csv(out / "lots" / f"lots_sold_{name}.csv", index=False)
    b.to_csv(out / "lots" / f"lots_open_at_end_{name}.csv", index=False)


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=int, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--scramble-labels", type=int, default=None)
    ap.add_argument("--quick", action="store_true", help="tests only: skip drift/sensitivity/placebo/stress")
    a = ap.parse_args(argv)
    t0 = time.time()
    ok, msg = VM.verify(require_code_frozen=a.synthetic is None)
    print(msg, flush=True)
    if not ok:
        sys.exit("ABORT: manifest-vs-disk check failed")
    if a.synthetic is None:
        if a.out:
            sys.exit("ABORT: real runs write only to results/v6/v6.3/")
        cf = [r for r in VM.records()[1] if str(r.get("entry", "")).startswith("CODE FROZEN")][-1]
        for lg in PRECONDITION_LOGS:
            txt = (ROOT / lg).read_text() if (ROOT / lg).exists() else ""
            if lg not in cf["files"] or not txt.rstrip().endswith("OK") or "skipped" in txt:
                sys.exit(f"ABORT: pre-condition test log {lg} missing from CODE FROZEN, not passing, or with skipped "
                         "(real-data) tests; r4: real runs need the full suites (PREREGISTRATION_r4.md §15.7)")
        raw = load_raw_v63()
    else:
        import synthetic_v63
        raw = synthetic_v63.make_raw(a.synthetic)
    out = Path(a.out) if a.out else ROOT / "results/v6/v6.3"
    for d in ("trades", "lots"):
        (out / d).mkdir(parents=True, exist_ok=True)
    res = run_all(raw, out, a, t0)
    return res


def run_all(raw, out, a, t0):
    P, F, V, SH, M = prepare(raw)
    E = Engine(P, lt_rule="calendar")
    G = grid()
    assert len(G) == NG and all(g[3] <= 4 for g in G)
    names = [g[1] for g in G]
    PTH = paths([g[2] for g in G], M, SH, P["index"])
    _G.update(E=E, PTH=PTH, F=F)
    last = E.dates[-1]; n = len(E.dates)
    snaps = sorted({pd.Timestamp(f"{y}-12-31") for y in range(2016, last.year)} | {pd.Timestamp(x) for c in CYCLES.values() for x in c if x} | {last})
    # coverage (daily family counts per side)
    cov = pd.DataFrame({f"{s}_n_families": V[s].notna().sum(axis=1) for s in V}, index=P["index"])
    cov.to_csv(out / "family_coverage_daily.csv")
    sell_phase_stats(G, M, SH, P["index"]).to_csv(out / "sell_phase_stats.csv", index=False)     # r4, per variant (R4-8)
    # 1. full runs of all NG (selection material)
    full = prun([(k, START, None, snaps, True, 0) for k in range(NG)])
    for k, r in enumerate(full):
        save_run(r, f"grid{k:02d}_full", out)
    print(f"[{time.time()-t0:5.0f}s] {NG} full runs", flush=True)
    # 2. walk-forward
    sched = []
    for y in range(WF_FIRST, last.year + 1):
        cut = pd.Timestamp(f"{y-1}-12-31")
        o = [obj_snap(full[k], cut) for k in range(NG)]
        sched.append((f"{y}-01-01", int(np.argmax(o))))          # argmax = lowest index on ties
    T, EV, sw = chain(sched, PTH, n)
    _G["PTH"] = PTH + [(T, EV)]
    WFK = NG
    daily = list(E.dates[E.dates >= pd.Timestamp("2019-01-01")])
    wf = prun([(WFK, "2019-01-01", None, daily, True, 0)], 1)[0]
    bh = E.run(BuyHold({"BTC": 1.0}), "2019-01-01", snapshots=daily)
    save_run(wf, "wf_chain", out); save_run(bh, "bh_2019", out)
    pd.DataFrame(sw).to_csv(out / "refit_switches.csv", index=False)
    # per-rule walk-forward: selection restricted to each rule's grid (rule-level gates). r4: every rule also gets an
    # E0-only chain "<rule>-E0" (same rule, re-entry variant E0 only) = the pre-declared control chain (R4-3)
    rules = [lab for rl in sorted({g[0] for g in G}) for lab in (rl, f"{rl}-E0")]
    ks_of = lambda lab: [k for k in range(NG) if G[k][0] == lab.split("-")[0] and (not lab.endswith("-E0") or G[k][2]["variant"] == "E0")]
    per_rule = {}
    for rl in rules:
        ks = ks_of(rl)
        sc = [(f"{y}-01-01", ks[int(np.argmax([obj_snap(full[k], pd.Timestamp(f'{y-1}-12-31')) for k in ks]))]) for y in range(WF_FIRST, last.year + 1)]
        Tr, EVr, swr = chain(sc, PTH, n)
        _G["PTH"] = PTH + [(T, EV), (Tr, EVr)]
        rr = prun([(NG + 1, "2019-01-01", None, daily, True, 0)], 1)[0]
        save_run(rr, f"wf_{rl}", out)
        # static split: choose on train, validation report, holdout once
        tr_k = ks[int(np.argmax([obj_snap(full[k], TRAIN_END) for k in ks]))]
        _G["PTH"] = PTH
        val, hold = prun([(tr_k, VAL_START, VAL_END, snaps, True, 0), (tr_k, HOLD_START, None, snaps, True, 0)], 2)
        save_run(val, f"split_val_{rl}", out); save_run(hold, f"split_holdout_{rl}", out)
        per_rule[rl] = {"schedule": sc, "wf": rr, "switches": swr, "split_k": tr_k, "val": val, "hold": hold}
    print(f"[{time.time()-t0:5.0f}s] walk-forward + split", flush=True)
    bh_h = E.run(BuyHold({"BTC": 1.0}), HOLD_START, snapshots=snaps)
    bh_full = E.run(BuyHold({"BTC": 1.0}), START, snapshots=snaps)
    save_run(bh_h, "bh_holdout", out); save_run(bh_full, "bh_full", out)
    # 3. LOCO (fresh $10k per cycle)
    loco_runs = prun([(k, c[0], c[1], (), True, 0) for c in CYCLES.values() for k in range(NG)])
    LO = {c: loco_runs[j * NG:(j + 1) * NG] for j, c in enumerate(CYCLES)}
    bh_c = {c: E.run(BuyHold({"BTC": 1.0}), s, e) for c, (s, e) in CYCLES.items()}
    # 4. G3 trial variance: every grid point, fixed, 2019+, after-tax daily
    tri = prun([(k, "2019-01-01", None, daily, False, 0) for k in range(NG)])
    var_tr = float(np.var([active_ret(r, bh).pipe(lambda x: x.mean() / x.std(ddof=1)) for r in tri], ddof=1))
    # 5. fixed-point track
    fixed = {}
    for p, nm in list(FIXED.items()) + list(CONTROLS.items()):     # r4: E0 controls run beside P1-P3 (report-only)
        k = names.index(nm)
        f19, fh = prun([(k, "2019-01-01", None, daily, True, 0), (k, HOLD_START, None, snaps, True, 0)], 2)
        save_run(f19, f"fixed_{p}_2019", out); save_run(fh, f"fixed_{p}_holdout", out)
        fixed[p] = {"k": k, "r19": f19, "hold": fh, "full": full[k]}
    # ---------- gates ----------
    # v5 reference (not a trial): WF re-run from the published schedules on the v6.3 engine (calendar LT rule);
    # holdout = published v5 split rows (v5 static-split params were not archived; age365 LT rule as published).
    v5s = pd.read_csv(ROOT / "results/v5/split_all_seeds.csv")
    v5h = v5s[(v5s.period == "holdout") & v5s.variant.str.startswith("cycle_only")].set_index("seed")
    v5w_rows = []
    if a.synthetic is None:
        for seed, st5 in v5_strategies(E, raw).items():
            r5 = E.run(st5, "2019-01-01", snapshots=snaps)
            save_run(r5, f"v5_reference_wf_seed{seed}", out)
            v5w_rows.append({"seed": seed, "cagr_after_tax": cagr(r5), "max_drawdown": r5["maxdd"], "trades": r5["trades"],
                             "after_tax_usd": r5["after_tax_value"], "btc_equiv_after_tax": btc_count(r5, last)})
    v5w = pd.DataFrame(v5w_rows).set_index("seed") if v5w_rows else None
    if v5w_rows:
        pd.DataFrame(v5w_rows).to_csv(out / "references_v5.csv", index=False)
    gates = []

    def g1(r, bhr=None):
        bhr = bhr or (bh if r["dates"][0] >= pd.Timestamp("2019-01-01") else bh_full)
        out_ = {}
        for c, (s, e) in G1_WIN.items():
            e = e or str(last.date())
            m, h = at(r, e) / at(r, s), at(bhr, e) / at(bhr, s)
            out_[c] = (m > h, round(m, 4), round(h, 4), len(strat_trades(r, s, e)))
        return out_

    def g2(r_wf, r_hold):
        bhr = bh if r_wf["dates"][0] >= pd.Timestamp("2019-01-01") else bh_full
        hc, bc = cagr(r_hold), cagr(bh_h)
        st = len(strat_trades(r_hold))
        m, h = at(r_wf, last) / at(r_wf, "2023-12-31"), at(bhr, last) / at(bhr, "2023-12-31")
        sw_ = len(strat_trades(r_wf, "2023-12-31", None))
        return (hc > bc and st > 0) and (m > h and sw_ > 0), dict(holdout_cagr=round(hc, 4), bh_holdout_cagr=round(bc, 4), holdout_trades=st,
                                                              wf2024_ratio=round(m, 4), bh2024_ratio=round(h, 4), wf2024_trades=sw_)

    def g4(sel):
        res_ = {}
        for c in CYCLES:
            if sel is None:
                others = [o for o in CYCLES if o != c]
                k = int(np.argmax([np.mean([obj_final(LO[o][k]) for o in others]) for k in range(NG)]))
            else:
                k = sel
            r = LO[c][k]
            res_[c] = (r["after_tax_value"] > bh_c[c]["after_tax_value"] and len(strat_trades(r)) > 0, k,
                       round(r["after_tax_value"] / r["start_cash"], 4), round(bh_c[c]["after_tax_value"] / bh_c[c]["start_cash"], 4), len(strat_trades(r)))
        return res_

    def g4_rule(ks):
        res_ = {}
        for c in CYCLES:
            others = [o for o in CYCLES if o != c]
            k = ks[int(np.argmax([np.mean([obj_final(LO[o][k]) for o in others]) for k in ks]))]
            r = LO[c][k]
            res_[c] = (r["after_tax_value"] > bh_c[c]["after_tax_value"] and len(strat_trades(r)) > 0, k,
                       round(r["after_tax_value"] / r["start_cash"], 4), round(bh_c[c]["after_tax_value"] / bh_c[c]["start_cash"], 4), len(strat_trades(r)))
        return res_

    def gate_a(r_wf, r_hold):
        if v5w is None:
            return None, {"note": "synthetic mode: no v5 reference"}
        w, h = cagr(r_wf), cagr(r_hold)
        wins_w = sum(1 for s in SEEDS if w > v5w.loc[s, "cagr_after_tax"] and r_wf["maxdd"] <= v5w.loc[s, "max_drawdown"])
        wins_h = sum(1 for s in SEEDS if h > v5h.loc[s, "cagr_after_tax"] and r_hold["maxdd"] <= v5h.loc[s, "max_drawdown"])
        return wins_w >= 2 and wins_h >= 2, dict(wf_cagr=round(w, 4), hold_cagr=round(h, 4), v5_wf=list(v5w.loc[SEEDS, "cagr_after_tax"]),
                                                 v5_hold=list(v5h.loc[SEEDS, "cagr_after_tax"]), wins_wf=wins_w, wins_hold=wins_h)

    model_rows, dsr_rows, loco_rows = [], [], []
    for rl, d in per_rule.items():
        ks = ks_of(rl)
        G1 = g1(d["wf"]); G2, g2d = g2(d["wf"], d["hold"]); G4 = g4_rule(ks)
        D = dsr(active_ret(d["wf"], bh).to_numpy(), var_tr); A, ad = gate_a(d["wf"], d["hold"])
        dsr_rows.append({"model": f"WF {rl}", **D})
        for c, v in G4.items():
            loco_rows.append({"model": rl, "held_out": c, "win": v[0], "grid": names[v[1]], "model_x": v[2], "bh_x": v[3], "trades": v[4]})
        model_rows.append({"model": f"WF {rl}", "kind": "rule E0-only control chain (walk-forward selected)" if rl.endswith("-E0") else "rule (walk-forward selected)", "G1": all(v[0] for v in G1.values()), "G1_detail": J(G1),
                           "G2": G2, "G2_detail": J(g2d), "G3": D["DSR"] >= 0.95, "DSR": round(D["DSR"], 4), "G4": all(v[0] for v in G4.values()),
                           "A": A, "A_detail": J(ad), "split_choice": names[d["split_k"]]})
    for p, d in fixed.items():
        G1 = g1(d["full"]); G2, g2d = g2(d["full"], d["hold"]); G4 = g4(d["k"])
        D = dsr(active_ret(d["r19"], bh).to_numpy(), var_tr); dsr_rows.append({"model": f"fixed {p}", **D})
        for c, v in G4.items():
            loco_rows.append({"model": f"fixed {p}", "held_out": c, "win": v[0], "grid": names[v[1]], "model_x": v[2], "bh_x": v[3], "trades": v[4]})
        model_rows.append({"model": f"fixed {p}", "kind": (f"fixed point {FIXED[p]}" if p in FIXED else f"E0 control {CONTROLS[p]} (report-only)"), "G1": all(v[0] for v in G1.values()), "G1_detail": J(G1),
                           "G2": G2, "G2_detail": J(g2d), "G3": D["DSR"] >= 0.95, "DSR": round(D["DSR"], 4), "G4": all(v[0] for v in G4.values()),
                           "A": None, "A_detail": "", "split_choice": ""})
    pd.DataFrame(dsr_rows).to_csv(out / "dsr.csv", index=False)
    # r4: each P track vs its pre-declared E0 control (same grid point, no sell-phase re-entry), report-only
    pd.DataFrame([{"track": p, "grid": FIXED[p], "control": CONTROLS[f"{p}_E0"],
                   "design_objective_full": round(obj_final(fixed[p]["full"]), 6), "control_design_objective_full": round(obj_final(fixed[f"{p}_E0"]["full"]), 6),
                   "cagr_after_tax_2019": round(cagr(fixed[p]["r19"]), 4), "control_cagr_after_tax_2019": round(cagr(fixed[f"{p}_E0"]["r19"]), 4),
                   "trades_2019": fixed[p]["r19"]["trades"], "control_trades_2019": fixed[f"{p}_E0"]["r19"]["trades"]} for p in FIXED]
                 ).to_csv(out / "controls_e0.csv", index=False)
    pd.DataFrame(loco_rows).to_csv(out / "loco.csv", index=False)
    # walk-forward / split tables
    pd.DataFrame([{"rule": rl, "year": s[:4], "grid": names[k]} for rl, d in per_rule.items() for s, k in d["schedule"]]).to_csv(out / "walkforward_schedules.csv", index=False)
    pd.DataFrame([{"model": f"WF {rl}", "start": "2019-01-01", "end": str(last.date()), "cagr_after_tax": round(cagr(d["wf"]), 4),
                   "after_tax_usd": round(d["wf"]["after_tax_value"], 2), "btc_equiv_after_tax": round(btc_count(d["wf"], last), 4),
                   "maxdd": round(d["wf"]["maxdd"], 4), "trades": d["wf"]["trades"], "taxes_paid": round(d["wf"]["taxes_paid"], 2)} for rl, d in per_rule.items()]
                 + [{"model": "B&H", "start": "2019-01-01", "end": str(last.date()), "cagr_after_tax": round(cagr(bh), 4), "after_tax_usd": round(bh["after_tax_value"], 2),
                     "btc_equiv_after_tax": round(btc_count(bh, last), 4), "maxdd": round(bh["maxdd"], 4), "trades": bh["trades"], "taxes_paid": round(bh["taxes_paid"], 2)}]
                 ).to_csv(out / "walkforward.csv", index=False)
    pd.DataFrame([{"rule": rl, "choice": names[d["split_k"]], "period": per, "start": str(r["dates"][0].date()), "end": str(r["dates"][-1].date()),
                   "cagr_after_tax": round(cagr(r), 4), "after_tax_usd": round(r["after_tax_value"], 2), "maxdd": round(r["maxdd"], 4), "trades": r["trades"]}
                  for rl, d in per_rule.items() for per, r in (("validation", d["val"]), ("holdout (reject-only gate G2)", d["hold"]))]).to_csv(out / "split.csv", index=False)
    print(f"[{time.time()-t0:5.0f}s] gates G1-G4, A", flush=True)
    # ---------- R: restatement drift (full refit) ----------
    drift_rows = []
    if not a.quick:
        base_dates = {m["model"]: None for m in model_rows}
        base = {f"WF {rl}": d["wf"] for rl, d in per_rule.items()} | {f"fixed {p}": d["full"] for p, d in fixed.items()}
        base_v = {m["model"]: (m["G1"], m["G2"]) for m in model_rows}
        for ds in SEEDS:
            rawd, md = drift_raw(raw, ds)
            Pd, Fd, Vd, SHd, Md = prepare(rawd)
            Ed = Engine(Pd, lt_rule="calendar")
            PTHd = paths([g[2] for g in G], Md, SHd, Pd["index"])
            _G.update(E=Ed, PTH=PTHd)
            fulld = prun([(k, START, None, snaps, False, 0) for k in range(NG)])
            for rl in rules:
                ks = ks_of(rl)
                sc = [(f"{y}-01-01", ks[int(np.argmax([obj_snap(fulld[k], pd.Timestamp(f'{y-1}-12-31')) for k in ks]))]) for y in range(WF_FIRST, last.year + 1)]
                Tr, EVr, _ = chain(sc, PTHd, n)
                _G["PTH"] = PTHd + [(Tr, EVr)]
                rr = prun([(NG, "2019-01-01", None, snaps, True, 0)], 1)[0]
                tk = ks[int(np.argmax([obj_snap(fulld[k], TRAIN_END) for k in ks]))]
                _G["PTH"] = PTHd
                hd = prun([(tk, HOLD_START, None, snaps, True, 0)], 1)[0]
                drift_rows.append(_drift_row(f"WF {rl}", ds, md, rr, hd, base, base_v, g1, g2))
            for p, d in fixed.items():
                rr, hd = prun([(d["k"], START, None, snaps, True, 0), (d["k"], HOLD_START, None, snaps, True, 0)], 2)
                drift_rows.append(_drift_row(f"fixed {p}", ds, md, rr, hd, base, base_v, g1, g2))
        _G.update(E=E, PTH=PTH)
        pd.DataFrame(drift_rows).to_csv(out / "restatement_drift.csv", index=False)
        print(f"[{time.time()-t0:5.0f}s] restatement drift", flush=True)
    # r4 selection rule (R4-3/R4-5, PREREGISTRATION_r4 section 7): per rule, the all-variant WF chain is SELECTED only if
    # its walk-forward out-of-sample design objective over 2019-01-01..VAL_END (holdout excluded) is strictly greater than
    # the E0-only chain's; otherwise (ties included) the E0-only chain is selected. Only the selected chain can be
    # PASS-PROVISIONAL and it must pass every gate; the holdout (G2) can only reject.
    sel = {}
    for rl in sorted({g[0] for g in G}):
        ov, oc = obj_snap(per_rule[rl]["wf"], VAL_END), obj_snap(per_rule[f"{rl}-E0"]["wf"], VAL_END)
        sel[rl] = rl if ov > oc else f"{rl}-E0"
        for m in model_rows:
            if m["model"] in (f"WF {rl}", f"WF {rl}-E0"):
                m["selected"] = m["model"] == f"WF {sel[rl]}"
                m["selection_detail"] = J({"wf_oos_design_objective_to_VAL_END": round(ov, 6), "e0_chain": round(oc, 6), "selected": sel[rl]})
    for m in model_rows:
        rows = [x for x in drift_rows if x["model"] == m["model"]]
        m["R"] = (all(x["pass"] for x in rows) if rows else None)
        m["verdict"] = "CONTROL (report-only; never accepted, never a reason to reject)" if m["kind"].startswith("E0 control") else (
            "NOT SELECTED (r4 selection rule: the other chain of this rule was selected; report-only)") if m["kind"].startswith("rule") and not m.get("selected") else "PASS-PROVISIONAL" if all(m[g] for g in ("G1", "G2", "G3", "G4", "R")) and (m["A"] is True or a.synthetic is not None) and m["kind"].startswith("rule") else (
            "SCREEN PASS (fixed point; reject-only screen G1,G2,G4,R)" if not m["kind"].startswith("rule") and all(m[g] for g in ("G1", "G2", "G4", "R")) else "REJECT")
    pd.DataFrame(model_rows).to_csv(out / "gates.csv", index=False)
    # ---------- sensitivity, owner scores, false alarms, placebo, stress (report-only) ----------
    sens = []
    if not a.quick:
        for p, d in fixed.items():
            for lab, kw in (("slippage x2", {"slip": 2 * C.SLIPPAGE}), ("one-day delay", {"delay": 1})):
                Es = Engine(P, lt_rule="calendar", slip=kw.get("slip", C.SLIPPAGE))
                Tk, evk = PTH[d["k"]]
                r = Es.run(follower(Es, Tk, evk, kw.get("delay", 0)), "2019-01-01", snapshots=snaps)
                sens.append({"model": f"fixed {p}", "case": lab, "cagr_after_tax": round(cagr(r), 4), "base_cagr": round(cagr(d["r19"]), 4), "trades": r["trades"]})
        for rl, d in per_rule.items():
            for lab, kw in (("slippage x2", {"slip": 2 * C.SLIPPAGE}), ("one-day delay", {"delay": 1})):
                Es = Engine(P, lt_rule="calendar", slip=kw.get("slip", C.SLIPPAGE))
                Tr, EVr, _ = chain(d["schedule"], PTH, n)
                r = Es.run(follower(Es, Tr, EVr, kw.get("delay", 0)), "2019-01-01", snapshots=snaps)
                sens.append({"model": f"WF {rl}", "case": lab, "cagr_after_tax": round(cagr(r), 4), "base_cagr": round(cagr(d["wf"]), 4), "trades": r["trades"]})
        pd.DataFrame(sens).to_csv(out / "sensitivity.csv", index=False)
    ev_h = hindsight(E, a.scramble_labels)
    pd.DataFrame(ev_h, columns=["date", "price", "type", "move_to_next"]).to_csv(out / "hindsight_events.csv", index=False)
    reported = {f"WF {rl}": d["wf"] for rl, d in per_rule.items()} | {f"fixed {p}": full[d["k"]] for p, d in fixed.items()}
    osr, far = [], []
    for lab, r in reported.items():
        osr += owner_scores(r, ev_h, lab)
        far += false_alarms(r, lab)
    cyc_rows = []
    for lab, r in list(reported.items()) + [("B&H (2019 start)", bh), ("B&H (2016-03-01 start)", bh_full)]:
        for c, (s, e) in CYCLES.items():
            e = e or str(last.date())
            if pd.Timestamp(s) < r["dates"][0]:
                continue
            cyc_rows.append({"model": label_ok(lab), "event": f"cycle {c}", "event_date": f"{s}..{e}", "btc_count_start": round(btc_count(r, s), 6),
                             "btc_count_end": round(btc_count(r, e), 6), "btc_count_ratio": round(btc_count(r, e) / btc_count(r, s), 4),
                             "btc_count_diff": round(btc_count(r, e) - btc_count(r, s), 6)})
    pd.DataFrame(osr + cyc_rows).to_csv(out / "per_cycle_owner_scores.csv", index=False)
    fa = pd.DataFrame(far)
    if len(fa):
        summ_ = fa.groupby(["model", "cycle", "side"]).agg(tranches=("false_alarm", "size"), false_alarms=("false_alarm", "sum"),
                                                           btc_cost_false_alarms=("btc_cost_vs_365d_later", lambda x: x[fa.loc[x.index, "false_alarm"]].sum())).reset_index()
        summ_["date"] = "SUMMARY"
        fa = pd.concat([fa, summ_], ignore_index=True)
    fa.to_csv(out / "false_alarm_tranches.csv", index=False)
    if not a.quick:
        pl = []
        for lab, r in list(reported.items()):
            pl.append(placebo(r, ev_h, lab))
        pd.DataFrame(pl).to_csv(out / "placebo.csv", index=False)
        st = []
        for f in (1.5, 0.6):
            rs = scaled_run_raw(raw, f)
            Ps, Fs, Vs, SHs, Ms = prepare(rs)
            Es = Engine(Ps, lt_rule="calendar")
            for p, d in fixed.items():
                Tk, evk = level_path(G[d["k"]][2], Ms, SHs, Ps["index"])
                cl = Ps["close"]["BTC"]; m_ = (cl.index > "2020-03-12") & (cl.index <= "2021-12-31")
                pk = cl[m_].idxmax(); ser = pd.Series(Tk, index=Ps["index"])
                first_cut = ser[(ser.index >= "2020-03-12") & (ser.diff() < 0)]
                fc = first_cut.index[0] if len(first_cut) else None
                dd_at = float(1 - cl[fc] / cl[cl.index <= fc].max()) if fc is not None else None
                st.append({"model": f"fixed {p}", "test": f"synthetic x{f} 2020-03-12..2021-04-13", "synthetic_peak": str(pk.date()),
                           "first_sell_decision": str(fc.date()) if fc is not None else None, "drawdown_from_running_high_at_first_sell": dd_at,
                           "stayed_in_until_20pct_off_peak": (fc is None or fc > pk or (dd_at is not None and dd_at >= 0.20))})
        for lab, r in reported.items():
            tr17 = [t for t in strat_trades(r, "2017-01-01", "2018-03-31") if t[2] == "SELL"]
            st.append({"model": lab, "test": "2017 blow-off (hold Jan-Dec 2017, exit after the Dec-2017 top)",
                       "sells_before_2017-12-16": sum(1 for t in tr17 if t[0] < pd.Timestamp("2017-12-16")),
                       "sells_2017-12-16..2018-03-31": sum(1 for t in tr17 if t[0] >= pd.Timestamp("2017-12-16"))})
        pd.DataFrame(st).to_csv(out / "stress.csv", index=False)
    info = {"version": "v6.3", "data_last_day": str(last.date()), "synthetic": a.synthetic, "scramble_labels": a.scramble_labels,
            "lags": LAGS_V63, "n_configs": NG, "n_trials_for_dsr": N_TRIALS, "sr_sd_floor_yr": SR_SD_FLOOR_YR,
            "input_sha256": {} if a.synthetic is not None else {str(p.relative_to(ROOT)): sha(p) for p in sorted(list(HIST.glob("*.csv")) + list(HIST.glob("universe/*")))},
            "code_sha256": {f: sha(ROOT / "src" / f) for f in ("data_v63.py", "signals_v63.py", "strategy_v63.py", "run_v63.py", "verify_manifest_v63.py", "engine.py", "strategy_v61.py", "config.py")},
            "runtime_s": round(time.time() - t0)}
    (out / "run_info.json").write_text(json.dumps(info, indent=1))
    model = {"version": "v6.3", "status": "see gates.csv; PASS-PROVISIONAL at most; only the forward paper trade can accept",
             "walkforward_schedules": {rl: [(s, names[k]) for s, k in d["schedule"]] for rl, d in per_rule.items()},
             "static_split_choice": {rl: names[d["split_k"]] for rl, d in per_rule.items()}, "fixed_points": FIXED,
             "grid": [{"rule": g[0], "name": g[1], "cfg": g[2], "fitted_choices": g[3]} for g in G]}
    (out / "model_v6.3.json").write_text(json.dumps(model, indent=1, default=str))
    print(f"[{time.time()-t0:5.0f}s] done -> {out}", flush=True)
    return {"out": out}


def J(o):
    return json.dumps(o, default=lambda x: x.item() if hasattr(x, 'item') else str(x))


def v5_schedules():
    """v5 cycle-only published walk-forward schedules (results/v5/walkforward_schedules.csv, 3 dp); seed 42 trade years
    2020-2026 replaced by the full-precision params in results/v5/sample_run_2020_model.json (addendum C7)."""
    S = pd.read_csv(ROOT / "results/v5/walkforward_schedules.csv")
    S = S[S.variant.str.startswith("cycle_only")]
    meta = {"seed", "variant", "trade_year", "fit"}
    full42 = {d[:4]: p for d, p in json.loads((ROOT / "results/v5/sample_run_2020_model.json").read_text())["schedule"]}
    out = {}
    for seed, g in S.groupby("seed"):
        sched = []
        for _, r in g.sort_values("trade_year").iterrows():
            yr = str(int(r.trade_year))
            if seed == 42 and yr in full42:
                p = dict(full42[yr])
            else:
                p = {k: r[k] for k in g.columns if k not in meta}
                p["reentry_up"] = None if pd.isna(p["reentry_up"]) else float(p["reentry_up"])
                for k in ("smooth", "slots", "min_age", "cooldown", "min_hold"):
                    p[k] = int(p[k])
            p["alt_max"] = 0.0
            sched.append((f"{yr}-01-01", p))
        out[int(seed)] = sched
    return out


def v5_strategies(E, raw=None):
    """v5 reference strategies on the v6.3 engine (BTC-only panel, lt_rule calendar). r4: built from the read-only
    snapshot (data_v63 loader) exactly as paper_log_v63.v5_features does: v5's compute_v5 on the v6.3 panel with the raw
    Coin Metrics frame (v5's own +1 d cycle-signal lag; F&G/funding d+0 with 3-day ffill = v5 LAGS). No live history/ read
    (Auditor interim memo section 5). Equality with v5's own data_v5 path is pinned by tests on the snapshot copies."""
    from strategy_v5 import CycleAltStrategy, compute_v5
    raw = load_raw_v63() if raw is None else raw
    P5 = build_panel_v63(raw)
    assert P5["index"].equals(E.dates), "v5 panel dates differ from the v6.3 engine dates"
    V5 = compute_v5(dict(P5, cm=raw["cm"]))
    return {seed: CycleAltStrategy(V5, E.assets, sch, E.dates) for seed, sch in v5_schedules().items()}


def label_ok(x):
    return x


def _drift_row(model, ds, md, rr, hd, base, base_v, g1, g2):
    b = base[model]
    G1d = g1(rr); G2d, _ = g2(rr, hd)
    same_dates = [t[0] for t in strat_trades(rr)] == [t[0] for t in strat_trades(b)]
    dc = cagr(rr) - cagr(b)
    v1 = all(v[0] for v in G1d.values())
    ok = abs(dc) <= 0.02 and v1 == base_v[model][0] and G2d == base_v[model][1] and same_dates
    return {"model": model, "drift_seed": ds, "max_drift": round(md, 4), "d_cagr_pp": round(100 * dc, 3), "G1_same": v1 == base_v[model][0],
            "G2_same": G2d == base_v[model][1], "trade_dates_identical": same_dates, "pass": ok}


def placebo(r, events, label, draws=PLACEBO_DRAWS):
    """Time-matched random-date placebo (report-only; 200 draws per seed x seeds 42/1/2): the run's BTC trades (same
    direction, same change in BTC share of the account at the time) moved to random dates: a sell uniform in
    [nearest hindsight top - 365 d, top + 180 d], a buy in [nearest bottom - 180 d, bottom + 180 d] (clipped to the run);
    the opening exposure is the run's own. Statistic: after-tax BTC count at the end."""
    E = _G["E"]
    tops = [d for d, _, k, _ in events if k == "top"]; bots = [d for d, _, k, _ in events if k == "bottom"]
    tr = [t for t in strat_trades(r) if t[1] == "BTC"]
    if not tr or not tops or not bots:
        return {"model": label, "draws": 0}
    vals = pd.Series(r["values"], index=r["dates"])
    init = sum(abs(t[5]) for t in r["trade_log"] if str(t[6]).startswith("initial") and t[2] == "BUY") / r["start_cash"]
    deltas = []
    for t in tr:
        pv = vals[vals.index < t[0]]
        v0 = float(pv.iloc[-1]) if len(pv) else r["start_cash"]
        deltas.append(((-1 if t[2] == "SELL" else 1) * abs(t[5]) / v0, t[0], t[2]))
    real = btc_count(r, r["dates"][-1])
    res = []
    for s_ in SEEDS:
        rng = np.random.default_rng(s_)
        for _ in range(draws):
            lv = np.full(len(E.dates), init)
            for dlt, d, side in deltas:
                ref = min(tops if side == "SELL" else bots, key=lambda x: abs((x - d).days))
                lo, hi = (ref - pd.Timedelta(days=365), ref + pd.Timedelta(days=180)) if side == "SELL" else (ref - pd.Timedelta(days=180), ref + pd.Timedelta(days=180))
                lo, hi = max(lo, r["dates"][0]), min(hi, r["dates"][-1])
                dd = lo + pd.Timedelta(days=int(rng.integers(0, max((hi - lo).days, 1))))
                lv[E.dates.searchsorted(dd):] += dlt
            rr = E.run(LevelFollower(E.assets, np.clip(lv, 0, 1), {}, ltdefer=0, max_per_year=MAX_CHANGES_365), r["dates"][0], snapshots=(), record=False)
            res.append(rr["after_tax_value"] / E.close_v[-1, 0])
    res = np.array(res)
    return {"model": label, "draws": len(res), "real_btc_after_tax": round(real, 6), "placebo_p50": round(float(np.median(res)), 6),
            "placebo_p80": round(float(np.quantile(res, 0.8)), 6), "placebo_p90": round(float(np.quantile(res, 0.9)), 6),
            "placebo_p95": round(float(np.quantile(res, 0.95)), 6), "percentile_of_real": round(float((res < real).mean()), 3)}


if __name__ == "__main__":
    main()
