"""WM v1.5 official procedure (plan section 5.5 selection / A-vs-B / embargo / veto, section 6.5-6.6 tests, section 10
report-only books, section 5.7 required series). Pure functions of (panels, params); all I/O happens in src/run_wm_v15.py.
Nothing here reads the clock or a random source other than the seeded bootstrap (constants.BOOT_SEED)."""
from __future__ import annotations
import json, math
from collections import OrderedDict
import numpy as np
import pandas as pd

from . import constants as K, signals as SG, regime as RG, stats as ST
from .book import Book, Opts

ARMS = ("MR", "MOM", "COMBO")


# ---------------------------------------------------------------- caches
class Ctx:
    """Signals and regime per parameter set on one panel (keyed by the knobs that change them)."""

    CACHE = 2                                                # small LRU: each signal set is several nD x nA arrays

    def __init__(self, P, base: dict | None = None):
        self.P, self.base = P, dict(base or K.P_DEFAULT)
        self._sig, self._reg = OrderedDict(), OrderedDict()

    def _lru(self, d, key, make):
        if key in d:
            d.move_to_end(key); return d[key]
        v = make(); d[key] = v
        while len(d) > self.CACHE:
            d.popitem(last=False)
        return v

    def params(self, **kw):
        p = dict(self.base); p.update(kw); return p

    def sig(self, p, variant_200w=False):
        key = (json.dumps({k: p[k] for k in sorted(p)}, sort_keys=True), variant_200w)
        return self._lru(self._sig, key, lambda: SG.compute(self.P, p, variant_200w))

    def reg(self, p, variant_200w=False):
        key = (json.dumps({k: p[k] for k in sorted(p)}, sort_keys=True), variant_200w)
        return self._lru(self._reg, key, lambda: RG.compute(self.P, self.sig(p, variant_200w), p, RG.gap_and_detect(self.P, p)))

    def book(self, p, opts: Opts, start, end, variant_200w=False, gate=None):
        s = self.sig(p, variant_200w); r = self.reg(p, variant_200w)
        return Book(self.P, s, r, p, opts, gate=gate).run(start, end)


def bh(ctx: Ctx, start, end):
    return ctx.book(ctx.base, Opts(arm="BH"), start, end)


def v5_books(ctx: Ctx, start, end, **ok):
    return {seed: ctx.book(ctx.base, Opts(arm="V5", v5_seed=seed, **ok), start, end) for seed in sorted(ctx.P.ext["v5_levels"])}


# ---------------------------------------------------------------- selection (plan L736-747)
def grid(ctx: Ctx, w: str):
    start, end = K.WINDOWS[w]
    B = bh(ctx, start, end)["nav"]
    out = {}
    for z4 in K.Z4_GRID:
        for k in K.Z10_GRID:
            p = ctx.params(Z4=z4, Z10=k)
            res = ctx.book(p, Opts(arm="MR"), start, end)
            out[(z4, k)] = dict(res=res, J=ST.J(res["nav"], B))
    return out, B


def steps(pt):
    return round(abs(pt[0] - K.BASELINE[0]) / K.Z4_STEP) + abs(pt[1] - K.BASELINE[1]) // K.Z10_STEP


def select(Js: dict):
    """Highest J; tie set = within J_TIE_TOL of the max; then fewest steps from baseline, lower Z4, lower k (plan L740)."""
    m = max(Js.values())
    tie = [pt for pt, j in Js.items() if j >= m - K.J_TIE_TOL]
    return sorted(tie, key=lambda pt: (steps(pt), pt[0], pt[1]))[0], tie


def ab_decide(SA: float, SB: float, tol: float = K.AB1) -> str:
    """B wins only if S_B - S_A > AB1; ties (and anything closer) go to A (plan L747)."""
    return "B" if SB - SA > tol else "A"


def a_vs_b(ctx: Ctx, ptA, ptB, gridB):
    """S_A: A-tuned MR book from a fresh 100% BTC start on 2020-07-01 through W_CUT. S_B: B's grid entry at ptB.
    Determinism check (plan L747): the A-tuned common-period run must equal B's grid entry at ptA exactly."""
    start, end = K.COMMON_START, K.W_CUT
    B = bh(ctx, start, end)["nav"]
    resA = ctx.book(ctx.params(Z4=ptA[0], Z10=ptA[1]), Opts(arm="MR"), start, end)
    ref = gridB[ptA]["res"]["nav"]
    same = bool(resA["nav"].index.equals(ref.index) and np.array_equal(resA["nav"].to_numpy(), ref.to_numpy()))
    if not same:
        raise RuntimeError("determinism check failed: A-tuned common-period run != window-B grid entry at the A point")
    SA, SB = ST.J(resA["nav"], B), gridB[ptB]["J"]
    win, win_r = ab_decide(SA, SB), ab_decide(SA, SB, K.AB1_ROUNDED)
    return dict(S_A=SA, S_B=SB, diff=SB - SA, AB1=K.AB1, winner=win, winner_at_AB1_0p012=win_r,
                decision_differs_at_0p012=win != win_r, determinism_check="PASS (exact array equality)")


# ---------------------------------------------------------------- series and tables (plan section 5.7, L929)
def series_table(res, zero_cost_nav=None) -> pd.DataFrame:
    d = pd.DataFrame({k: res[k] for k in ("nav", "cash", "btc", "turnover", "costs", "hhi", "maxw", "nheld", "haircut")},
                     index=res["dates"])
    d["nav"] = np.asarray(res["nav"])
    d["cash_share"] = d["cash"] / d["nav"]; d["btc_share"] = d["btc"] / d["nav"]
    cw = 1 - d["cash_share"]
    d["crypto_hhi"] = np.where(cw > 0, d["hhi"] / np.maximum(cw, 1e-300) ** 2, 0.0)   # Herfindahl of crypto weights
    d["regime"] = res["regime"]
    d["hhi_trailing30"] = d["crypto_hhi"].rolling(30, min_periods=1).mean()
    d["maxw_trailing30"] = d["maxw"].rolling(30, min_periods=1).mean()
    if zero_cost_nav is not None:
        d["cost_drag_vs_zero_cost"] = np.log(np.asarray(zero_cost_nav)) - np.log(d["nav"])
    return d


def entries_table(res, P) -> pd.DataFrame:
    e = pd.DataFrame(res["entries"])
    if len(e) == 0:
        return pd.DataFrame(columns=["asset", "signal_date", "fill_date", "regime", "stage", "kind", "cohort", "contrib",
                                     "positive", "open_at_end", "iso_week"])
    e["signal_date"] = P.dates[e["sig_i"].to_numpy()].date; e["fill_date"] = P.dates[e["fill_i"].to_numpy()].date
    e["regime"] = e["regime"].map({0: "risk-off", 1: "BTC-led", 2: "alt-rotation"}).fillna("start")
    e["stage"] = e["stage"].map({1: "early", 2: "in-zone", 3: "already-moved"})
    e["positive"] = e["contrib"] > 0
    iso = pd.DatetimeIndex(e["signal_date"].astype(str)).isocalendar()
    e["iso_week"] = [f"{y}-W{w:02d}" for y, w in zip(iso["year"], iso["week"])]
    return e.drop(columns=["j", "sig_i", "fill_i"])


def floor_check(ent: pd.DataFrame) -> dict:
    alt = ent[ent["asset"] != "BTC"]
    n, w = len(alt), alt["iso_week"].nunique() if len(alt) else 0
    return dict(alt_entries=int(n), alt_event_weeks=int(w), btc_entries=int((ent["asset"] == "BTC").sum()),
                floor_met=bool(n >= K.FLOOR_ENTRIES and w >= K.FLOOR_WEEKS))


def by_group(ent: pd.DataFrame, col) -> list:
    if len(ent) == 0:
        return []
    g = ent.groupby(col, dropna=False)
    return [dict(group=str(k), entries=int(len(v)), positive=int(v["positive"].sum()),
                 contrib_sum=float(v["contrib"].sum())) for k, v in g]


def summary(nav, bhnav) -> dict:
    a = ST.active(nav, bhnav)
    return dict(start=str(nav.index[0].date()), end=str(nav.index[-1].date()), final_nav=float(nav.iloc[-1]),
                bh_final_nav=float(bhnav.iloc[-1]), cagr=ST.cagr(nav), bh_cagr=ST.cagr(bhnav), maxdd=ST.maxdd(nav),
                active_log_return=ST.J(nav, bhnav), active_sr_yr=ST.sharpe_daily(a) * math.sqrt(365), T=len(a))


# ---------------------------------------------------------------- gated copies (plan L415-419; src/veto_layer.py semantics)
def make_gate(P, p, flags: list, events: list):
    """Point-in-time size multiplier for alt entries in the gated copies. Macro C1 F&G(lag 1) <= 20, C2 BTC px_ma200 < 0
    and ma200_slope20 < 0, C3 BTC roc30 <= -0.15, C4 always UNKNOWN; EXTREME_RISK_OFF (n_true >= 3) -> GM1. EVENT_RISK:
    a sourced event dated t .. t+GM3 and added on or before t -> GM2. Red flags active on t (date_flagged <= t <= expires):
    veto -> 0, size-half -> GM4. Non-veto floor GM5. BTC is not gated (I-11)."""
    f = P.feats; dts = P.dates
    c1 = P.ext["fng_lag1"] <= 20
    c2 = (f["px_ma200"][:, 0] < 0) & (f["ma200_slope20"][:, 0] < 0)
    c3 = f["roc30"][:, 0] <= -0.15
    ntrue = c1.astype(int) + c2.astype(int) + c3.astype(int)
    macro = np.where(ntrue >= 3, p["GM1"], 1.0)
    ev = np.ones(len(dts))
    for e in events:
        if not str(e.get("source") or "").startswith(("http://", "https://")):
            continue
        try:
            d = pd.Timestamp(e["date"]); added = pd.Timestamp(e.get("added") or e["date"])
        except Exception:                                    # noqa: BLE001
            continue
        hit = (dts >= d - pd.Timedelta(days=p["GM3"])) & (dts <= d) & (dts >= added)
        ev[hit] = p["GM2"]
    sev = {}
    for fl in flags:
        try:
            a, b = pd.Timestamp(fl["date_flagged"]), pd.Timestamp(fl["expires"])
        except Exception:                                    # noqa: BLE001
            continue
        if not str(fl.get("source_url", "")).startswith(("http://", "https://")):
            continue
        sev.setdefault(str(fl.get("coin", "")).upper(), []).append((a, b, fl.get("severity")))
    idx = {a: j for j, a in enumerate(P.assets)}
    fm = np.ones(P.C.shape)
    for coin, lst in sev.items():
        if coin not in idx:
            continue
        j = idx[coin]
        for a, b, s in lst:
            m = (dts >= a) & (dts <= b)
            if s == "veto":
                fm[m, j] = 0.0
            elif s == "size-half":
                fm[m, j] = np.minimum(fm[m, j], p["GM4"])

    def gate(i, j):
        if j == 0:
            return 1.0
        if fm[i, j] == 0.0:
            return 0.0
        return max(macro[i] * ev[i] * fm[i, j], p["GM5"])
    return gate


# ---------------------------------------------------------------- neighbourhood (plan L365-386, L466-499)
NEIGH = {
    "T5": (15, 25), "Z1": (0.25, 0.35), "Z7": (0.15, 0.25), "Z2": (10.0, 20.0), "Z3": (0.40, 0.60), "Z4": (-0.10, 0.10),
    "Z5": (1.0, 2.0), "Z8": (1.0, 2.0), "Z9": (1.0, 2.0), "Z6": (0.75, 1.25), "Z10": (-1, 1), "Z11": (5, 15),
    "Z13": (15, 25), "Z12": (1 / 3, 2 / 3), "Z14": (4, 10), "Z15": (2,), "Z16": (-0.03, -0.01), "Z17": (0.03, 0.07),
    "Z18": (0.10, 0.20), "M1": (60.0, 80.0), "M2": (-60.0, -40.0), "M3": (1.4, 1.8), "M5": (1.8, 2.2), "M6": (2.3, 2.7),
    "M4": (70.0, 80.0), "M7": (75.0, 85.0), "M8": (70.0, 80.0), "M9": (90.0, 110.0), "C1": (0.15, 0.25),
    "B8": (0.025, 0.10), "B9": (2, 4), "B17": (2, 4), "B10": (150, 210), "B13": (0.0025, 0.0075), "B14": (0.0005, 0.0015),
    "B15": (0.0020, 0.0040), "B16": (0.0050, 0.0150), "B18": (0.25, 0.75), "B19": (0.0005, 0.0015), "CL1": (180, 220),
    "CL2": (20, 40), "HL1": (0.10, 0.20), "RL1": (5, 15), "R1": (0.60, 0.80), "R4": (5, 15), "Q1": (0.10, 0.30),
    "Q2": (0.40, 0.60), "Q3": (0.70, 0.90), "Q4": (0.90,), "Q5": (0.40, 0.60),
}
NEIGH_ARMS = {k: (("MOM",) if k[0] == "M" else ("COMBO",) if k == "C1" else ARMS) for k in NEIGH}


def neighbourhood(ctx: Ctx, pt, start, end, bhnav, rebuild_T5=None) -> list:
    rows = []
    for knob, vals in NEIGH.items():
        for v in vals:
            for arm in NEIGH_ARMS[knob]:
                if knob in ("Z4", "Z10"):
                    vv = (round(pt[0] + v, 10) if knob == "Z4" else pt[1] + v)
                    if (knob == "Z10" and not 1 <= vv <= 4) or (knob == "Z4" and not 0 < vv < 1):
                        continue
                else:
                    vv = v
                p = ctx.params(Z4=pt[0], Z10=pt[1]); p[knob] = vv
                c = ctx
                if knob == "T5":
                    if rebuild_T5 is None:
                        continue
                    c = rebuild_T5(vv); p = c.params(Z4=pt[0], Z10=pt[1], T5=vv)
                res = c.book(p, Opts(arm=arm, record=False), start, end)
                ent = res["entries"]
                rows.append(dict(knob=knob, value=vv, arm=arm, final_nav=float(res["nav"].iloc[-1]),
                                 entries=len(ent), alt_entries=sum(1 for e in ent if e["j"] > 0), maxdd=ST.maxdd(res["nav"])))
    return rows


# ---------------------------------------------------------------- the whole official procedure
def official(sel: Ctx, full: Ctx, hold: Ctx, flags=(), events=(), rebuild_T5=None, report_books=True, log=print) -> dict:
    """sel: discovery panel truncated at W_CUT (selection). full: discovery panel through DATA_END (veto continuation).
    hold: holdout-path panel through DATA_END (token-holdout veto)."""
    assert sel.P.dates[-1] == pd.Timestamp(K.W_CUT), "selection panel must end at W_CUT"
    assert full.P.dates[-1] <= pd.Timestamp(K.DATA_END)
    assert not (sel.P.role == "hold").any() and not (full.P.role == "hold").any(), "holdout token on a discovery path"
    R = dict(plan_sha256=K.PLAN_SHA256, N_official=K.N_OFFICIAL, windows=K.WINDOWS, data_end=str(full.P.dates[-1].date()))
    books = {}
    # 1. per-window grid and selection
    G, BH, pts = {}, {}, {}
    for w in ("A", "B"):
        log(f"grid window {w}")
        G[w], BH[w] = grid(sel, w)
        Js = {pt: g["J"] for pt, g in G[w].items()}
        pts[w], tie = select(Js)
        R[f"grid_{w}"] = [dict(Z4=pt[0], Z10=pt[1], J=j, steps=steps(pt)) for pt, j in sorted(Js.items())]
        R[f"chosen_{w}"] = dict(Z4=pts[w][0], Z10=pts[w][1], tie_set=[list(t) for t in tie])
    # 2. A vs B
    log("A vs B")
    R["a_vs_b"] = a_vs_b(sel, pts["A"], pts["B"], G["B"])
    W = R["a_vs_b"]["winner"]; R["chosen_window"] = W
    # 3. arms on both windows (selection data); trial Sharpes for DSR
    arm_res, trials = {}, []
    for w in ("A", "B"):
        start, end = K.WINDOWS[w]
        p = sel.params(Z4=pts[w][0], Z10=pts[w][1])
        for arm in ARMS:
            arm_res[(w, arm)] = G[w][pts[w]]["res"] if arm == "MR" else sel.book(p, Opts(arm=arm), start, end)
        for pt in G[w]:
            trials.append(ST.sharpe_daily(ST.active(G[w][pt]["res"]["nav"], BH[w])))
        for arm in ("MOM", "COMBO"):
            trials.append(ST.sharpe_daily(ST.active(arm_res[(w, arm)]["nav"], BH[w])))
    assert len(trials) == K.N_OFFICIAL, "trial count must equal the official N (plan L698)"
    R["trial_sr_yr"] = [t * math.sqrt(365) for t in trials]
    # 4. benchmarks + official tests on both windows (chosen window is official, the other is shown)
    pval = {}
    for w in ("A", "B"):
        start, end = K.WINDOWS[w]
        v5 = v5_books(sel, start, end)
        out = dict(bh=summary(BH[w], BH[w]), v5={str(s): summary(v["nav"], BH[w]) for s, v in v5.items()})
        out["v5_mean_final_nav"] = float(np.mean([v["nav"].iloc[-1] for v in v5.values()]))
        for arm in ARMS:
            res = arm_res[(w, arm)]; a = ST.active(res["nav"], BH[w])
            ent = entries_table(res, sel.P)
            d = summary(res["nav"], BH[w])
            d["beats_bh"] = d["final_nav"] > d["bh_final_nav"]
            d["beats_v5_every_seed"] = all(d["final_nav"] > v["nav"].iloc[-1] for v in v5.values())
            d["beats_v5_mean"] = d["final_nav"] > out["v5_mean_final_nav"]
            d["dsr_official"] = ST.dsr(a, K.N_OFFICIAL, trials)
            d["dsr_reference"] = {k: ST.dsr(a, n, trials)["DSR"] for k, n in K.N_REFERENCE.items()}
            d["dsr_N_family_report_only"] = ST.dsr(a, K.N_FAMILY, trials)["DSR"]
            d["floor"] = floor_check(ent)
            d["entries_by_regime"] = by_group(ent, "regime"); d["entries_by_stage"] = by_group(ent, "stage")
            d["entries_by_cohort"] = by_group(ent, "cohort")
            d["positive_events"] = int(ent["positive"].sum()) if len(ent) else 0
            out[arm] = d
            books[f"{w}_{arm}"] = res
            if w == W:
                pval[arm] = ST.one_sided_p(a.to_numpy())
        if w == W:
            mr = ST.active(arm_res[(w, "MR")]["nav"], BH[w]); mo = ST.active(arm_res[(w, "MOM")]["nav"], BH[w])
            pval["MR-MOM"] = ST.one_sided_p((mr - mo).dropna().to_numpy())
        R[f"window_{w}"] = out
        books[f"{w}_BH"] = dict(nav=BH[w])
    R["holm"] = ST.holm(pval)
    # 5. veto continuation on full data (embargo: pending orders and clocks carry; NAV <= W_CUT must be identical)
    R["veto"] = {}
    for w in ("A", "B"):
        start, _ = K.WINDOWS[w]
        bhf = bh(full, start, K.DATA_END)["nav"]
        assert np.array_equal(bhf[:K.W_CUT].to_numpy(), BH[w].to_numpy()), "BH continuation differs before the cutoff"
        vb = {}
        p = full.params(Z4=pts[w][0], Z10=pts[w][1])
        for arm in ARMS:
            res = full.book(p, Opts(arm=arm), start, K.DATA_END)
            if not np.array_equal(res["nav"][:K.W_CUT].to_numpy(), arm_res[(w, arm)]["nav"].to_numpy()):
                raise RuntimeError(f"embargo/truncation check failed: {w} {arm} NAV before the cutoff differs on full data")
            nv, bv = res["nav"][K.W_CUT:], bhf[K.W_CUT:]
            a = ST.active(nv, bv).to_numpy()
            J = ST.J(nv, bv); ub = ST.upper95(a)
            vb[arm] = dict(active_log_return=J, mean_daily_active=float(a.mean()), upper95_mean_daily_active=ub,
                           dropped=bool(J < 0 and ub < 0), official=(w == W), summary=summary(nv, bv),
                           pending_at_cutoff=len(arm_res[(w, arm)]["pending_end"]))
            books[f"{w}_{arm}_full"] = res
        v5f = v5_books(full, start, K.DATA_END)
        vb["v5_veto_window"] = {str(s): summary(v["nav"][K.W_CUT:], bhf[K.W_CUT:]) for s, v in v5f.items()}
        R["veto"][w] = vb
    # 5b. plan section 5.7 tables: each window's selection books, and the continuation books through data end
    R["tables_5_7"] = {}
    for w in ("A", "B"):
        start, end = K.WINDOWS[w]
        p = sel.params(Z4=pts[w][0], Z10=pts[w][1])
        R["tables_5_7"][f"{w}_selection"] = tables57(sel, p, {a: arm_res[(w, a)] for a in ARMS}, BH[w], start, end)
        pf = full.params(Z4=pts[w][0], Z10=pts[w][1])
        bhf = bh(full, start, K.DATA_END)["nav"]
        R["tables_5_7"][f"{w}_through_data_end"] = tables57(full, pf, {a: books[f"{w}_{a}_full"] for a in ARMS}, bhf,
                                                            start, K.DATA_END)
    # 6. token-holdout veto (holdout candidates; discovery-only regime and ranks), chosen window point and start
    log("token holdout")
    start, _ = K.WINDOWS[W]
    bhh = bh(hold, start, K.DATA_END)["nav"]
    p = hold.params(Z4=pts[W][0], Z10=pts[W][1])
    th = {}
    for arm in ARMS:
        res = hold.book(p, Opts(arm=arm, cand="hold"), start, K.DATA_END)
        a = ST.active(res["nav"], bhh).to_numpy(); J = ST.J(res["nav"], bhh); ub = ST.upper95(a)
        ent = entries_table(res, hold.P)
        th[arm] = dict(active_log_return=J, upper95_mean_daily_active=ub, dropped=bool(J < 0 and ub < 0),
                       entries=floor_check(ent),
                       sub_selection=summary(res["nav"][:K.W_CUT], bhh[:K.W_CUT]),
                       sub_veto=summary(res["nav"][K.W_CUT:], bhh[K.W_CUT:]))
        books[f"holdout_{arm}"] = res
    R["token_holdout"] = th
    # 7. verdict per arm on the chosen window (never "promoted": the live forward track is still required)
    R["verdict"] = {}
    for arm in ARMS:
        d = R[f"window_{W}"][arm]
        fails = []
        if not d["beats_bh"]: fails.append("does not beat BH-BTC")
        if not d["beats_v5_every_seed"]: fails.append("does not beat v5 cycle-only (every seed)")
        if R["veto"][W][arm]["dropped"]: fails.append("dropped by the mid-2024+ veto")
        if R["token_holdout"][arm]["dropped"]: fails.append("dropped by the token-holdout veto")
        if d["dsr_official"]["DSR"] < K.DSR_BAR: fails.append("DSR < 0.95 at N = 22")
        if not R["holm"][arm]["reject"]: fails.append("not significant under Holm (m = 4)")
        if arm == "MOM":
            fails.append("MOM is the comparison arm (plan L984)")
        if not d["floor"]["floor_met"]:
            v = "INSUFFICIENT EVIDENCE"
        else:
            v = "FAIL" if fails else "PASSES BACKTEST CRITERIA (not promoted: live forward track required)"
        R["verdict"][arm] = dict(verdict=v, reasons=fails, mr_beats_mom_holm=R["holm"]["MR-MOM"]["reject"])
    # 8. report-only books (chosen window, selection data, discovery): E0-paired and sensitivities; no p-values
    if report_books:
        log("report-only books")
        start, end = K.WINDOWS[W]; bw = BH[W]
        p = sel.params(Z4=pts[W][0], Z10=pts[W][1])
        E0 = arm_res[(W, "MR")]["nav"]
        gate = make_gate(sel.P, p, list(flags), list(events))
        rb = {}
        defs = {"MR_200w": (dict(arm="MR"), True, None)}
        for v in ("QIV", "R1", "R3", "QTO"):
            defs[f"E0_{v}"] = (dict(arm="MR", variant=v), False, None)
        for arm in ARMS:
            defs[f"{arm}_gated"] = (dict(arm=arm, variant="GATED"), False, gate)
            defs[f"{arm}_SX1"] = (dict(arm=arm, slip_mult=2.0), False, None)
            defs[f"{arm}_SX2"] = (dict(arm=arm, slip_mult=3.0), False, None)
            defs[f"{arm}_volz_x2"] = (dict(arm=arm, slip_volz_mult=2.0), False, None)
            defs[f"{arm}_volz_x3"] = (dict(arm=arm, slip_volz_mult=3.0), False, None)
            defs[f"{arm}_fill_t1close"] = (dict(arm=arm, fill="close1"), False, None)
            defs[f"{arm}_fill_t1open"] = (dict(arm=arm, fill="open1"), False, None)
            defs[f"{arm}_start_cash"] = (dict(arm=arm, start_cash=True), False, None)
        for name, (ok, v200, g) in defs.items():
            res = sel.book(p, Opts(**ok), start, end, variant_200w=v200, gate=g)
            d = summary(res["nav"], bw); d["vs_E0_log"] = float(math.log(res["nav"].iloc[-1] / E0.iloc[-1]))
            d["floor"] = floor_check(entries_table(res, sel.P))
            if v200:
                s2 = sel.sig(p, True); i0, i1 = sel.P.dates.get_loc(pd.Timestamp(start)), sel.P.dates.get_loc(pd.Timestamp(end))
                u = s2["used200w"][i0:i1 + 1] & (sel.P.role == "disc")[None, :] & sel.P.real[i0:i1 + 1]
                d["name_days_used_200w"] = int(u.sum())
                d["name_days_used_200d"] = int(((sel.P.role == "disc")[None, :] & sel.P.real[i0:i1 + 1]
                                                & np.isfinite(s2["B"][i0:i1 + 1])).sum() - u.sum())
            rb[name] = d; books[f"report_{name}"] = res
        for to in (180, 270, 540):
            pp = dict(p); pp["TO1"] = to
            res = sel.book(pp, Opts(arm="MR", variant="QTO"), start, end)
            d = summary(res["nav"], bw); d["vs_E0_log"] = float(math.log(res["nav"].iloc[-1] / E0.iloc[-1]))
            rb[f"E0_QTO_TO1_{to}"] = d
        zc = dict(p); zc.update(B13=0.0, B14=0.0, B15=0.0, B16=0.0)
        for arm in ARMS:
            books[f"zero_cost_{W}_{arm}"] = sel.book(zc, Opts(arm=arm, record=False), start, end)
        R["report_only"] = rb
        log("neighbourhood")
        R["neighbourhood"] = neighbourhood(sel, pts[W], start, end, bw, rebuild_T5)
    return R, books


# ---------------------------------------------------------------- plan section 5.7 tables
def _yearly(nav: pd.Series, bhnav: pd.Series) -> list:
    out = []
    for y in sorted(set(nav.index.year)):
        m = nav.index.year == y
        n, b = nav[m], bhnav[m]
        prev_n = nav[nav.index < n.index[0]]; prev_b = bhnav[bhnav.index < b.index[0]]
        n0 = prev_n.iloc[-1] if len(prev_n) else n.iloc[0]; b0 = prev_b.iloc[-1] if len(prev_b) else b.iloc[0]
        out.append(dict(year=int(y), ret=float(n.iloc[-1] / n0 - 1), bh_ret=float(b.iloc[-1] / b0 - 1)))
    return out


def _cycles(nav: pd.Series, bhnav: pd.Series) -> dict:
    out = {}
    for c, (a, b) in K.CYCLES.items():
        n = nav[(nav.index >= pd.Timestamp(a)) & (nav.index <= pd.Timestamp(b))]
        bb = bhnav[n.index] if len(n) else n
        if len(n) > 1:
            out[c] = dict(start=str(n.index[0].date()), end=str(n.index[-1].date()), ret=float(n.iloc[-1] / n.iloc[0] - 1),
                          bh_ret=float(bb.iloc[-1] / bb.iloc[0] - 1))
    return out


def tables57(ctx: Ctx, p: dict, books_by_arm: dict, bhnav: pd.Series, start, end) -> dict:
    P = ctx.P; s = ctx.sig(p); r = ctx.reg(p)
    i0, i1 = int(P.dates.get_loc(pd.Timestamp(start))), int(P.dates.get_loc(pd.Timestamp(end)))
    sl = slice(i0, i1 + 1)
    disc = (P.role == "disc")[None, :]
    base = (disc & P.real & P.listed)[sl]
    aged = base & (r["age"][sl] >= p["B10"])
    with np.errstate(invalid="ignore"):
        zone = aged & np.isfinite(s["B"][sl]) & (s["B"][sl] >= p["Z4"])
    conf = {f"c{k}": float(s[f"c{k}"][sl][zone].mean()) if zone.any() else float("nan") for k in range(1, 5)}
    conf["k_of_4_met"] = float((s["bcount"][sl][zone] >= p["Z10"]).mean()) if zone.any() else float("nan")
    elig200 = np.isfinite(P.feats["px_ma200"][sl])
    out = dict(buy_zone_name_days=int(zone.sum()), confirmation_pass_rate=conf,
               split_200d=dict(aged_name_days=int(aged.sum()), px_ma200_defined=int((aged & elig200).sum()),
                               px_ma200_undefined_ineligible=int((aged & ~elig200).sum())),
               arms={})
    finals = {}
    for arm, res in books_by_arm.items():
        nav = res["nav"]; finals[arm] = float(nav.iloc[-1])
        fills = pd.DataFrame(res["fills"], columns=["i", "j", "side", "kind", "q", "px", "c", "sig_i"]) if res["fills"] else None
        tpy = {}
        if fills is not None:
            yrs = P.dates[fills["i"].to_numpy()].year
            tpy = {int(y): int(n) for y, n in zip(*np.unique(yrs, return_counts=True))}
        ent = entries_table(res, P)
        out["arms"][arm] = dict(per_year=_yearly(nav, bhnav[nav.index]), cycles=_cycles(nav, bhnav[nav.index]),
                                trades_per_year=tpy, distinct_entry_signal_dates=int(ent["signal_date"].nunique()) if len(ent) else 0)
    order = sorted(finals, key=lambda a: -finals[a])
    out["rank_by_final_nav"] = {a: k + 1 for k, a in enumerate(order)}
    out["median_final_nav"] = float(np.median(list(finals.values())))
    return out
