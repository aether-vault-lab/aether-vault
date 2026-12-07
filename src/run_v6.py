"""Aether Vault v6 cycle-layer study.  Usage: python3 src/run_v6.py [n_samples] [seeds comma-separated]
Writes results/v6/. Compares v6 cycle-only vs v5 cycle-only (re-run here with the identical v5 code and
candidate draws), buy-and-hold BTC, the fixed v5 textbook rule and an unfitted v6 rule.
Paired design: for each seed, the v6 candidates are the v5 candidates (same draws) plus extra draws for
the new v6 settings, so any difference comes from the v6 signals/confluence, not from luckier draws."""
from __future__ import annotations
import json, sys, time
import multiprocessing as mp
import numpy as np
import pandas as pd
import config as C
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v5 import CycleAltStrategy, Oracle, V5_DEFAULT
from strategy_v6 import compute_v6, CycleV6Strategy, V6_DEFAULT, NEW_TOP_KEYS
from cycle_v6 import v6_features, FLAG_RULES, PP_KEYS, DK_KEYS, PCT_KEYS, DIV_KEYS
from cycle import zigzag
from strategy import BuyHold
from engine import Engine
from optimize import objective
import run_v5 as R5   # reuse v5 candidate sampler, ensemble, trade table, proximity, md table

N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
SEEDS = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [42, 1, 2]
OUT = C.RESULTS / "v6" / "v6.0"
OUT.mkdir(parents=True, exist_ok=True)
START, WF_FIRST, TOPK = R5.START, R5.WF_FIRST, R5.TOPK
DISC6 = dict(R5.DISC, bot_min_agree=[1, 2, 3])
CONT6 = {"pp_hot": (0.5, 1.0), "dk_hot": (0.8, 1.3), "pct_hot": (0.93, 0.995)}
MODELS = {"v5 cycle-only": CycleAltStrategy, "v6 cycle-only": CycleV6Strategy}
_G = {}


def sample6(base, seed):
    rng = np.random.default_rng(seed + 10_000)
    out = []
    for p in base:
        q = dict(p, alt_max=0.0)
        for k in NEW_TOP_KEYS: q[f"wt_{k}"] = 0.0 if rng.random() < 0.35 else float(rng.random())
        for k, (lo, hi) in CONT6.items(): q[k] = float(rng.uniform(lo, hi))
        q["bot_min_agree"] = [1, 2, 3][int(rng.integers(3))]
        out.append(q)
    return out


def ensemble6(ps):
    q = {}
    for k in ps[0]:
        v = [p[k] for p in ps]
        q[k] = max(set(v), key=v.count) if k in DISC6 else float(np.mean(v))
    return q


def _ev(args):
    model, p, start, end, snaps = args
    E, V = _G["E"], _G["V"]
    r = E.run(MODELS[model](V, E.assets, [(start, p)], E.dates), start, end, snapshots=snaps, record=False)
    yrs = (r["dates"][-1] - r["dates"][0]).days / 365.25
    return {"snapshots": r["snapshots"], "final": {"after_tax": r["after_tax_value"], "years": yrs,
                                                   "trades": r["trades"], "maxdd": r["maxdd"]}}


def evaluate(jobs):
    with mp.get_context("fork").Pool(7) as pool:
        return pool.map(_ev, jobs, chunksize=8)


def summ(r, name, E):
    s = R5.summ(r, name, E)
    s["taxes_paid_during"] = round(float(r["taxes_paid"]), 2)
    s["tax_due_if_liquidated_at_end"] = round(float(r["liquidation_tax"]), 2)
    return s


def per_cycle_scores(cm, last):
    """Score every v6 top signal (fixed round-number thresholds) against each hindsight top."""
    idx = pd.date_range("2011-01-01", last)
    f, peaks = v6_features(cm, idx)
    px = cm["PriceUSD"].copy(); px.index = px.index + pd.Timedelta(days=1); px = px.reindex(idx).ffill(limit=3)
    swings = zigzag(cm["PriceUSD"][(cm.index >= "2011-01-01") & (cm.index <= last)], 0.5, 1.0)
    tops = [(d, p) for d, p, k, *_ in swings if k == "top" and d >= pd.Timestamp("2016-01-01")]
    rows, fa = [], []
    for name, (col, th) in FLAG_RULES.items():
        x = f[col]
        on = (x >= th) & x.notna()
        ep_start, cur, prev = {}, None, None   # start of the firing episode (gaps <= 30 days merged) for each firing day
        for d in on[on].index:
            if prev is None or (d - prev).days > 30: cur = d
            ep_start[d] = cur; prev = d
        for d, p in tops:
            w = on[(on.index >= d - pd.Timedelta(days=120)) & (on.index <= d + pd.Timedelta(days=30))]
            fired = w[w].index
            refd = f["ref_peak_days"].get(d)
            ref_peak = (d - pd.Timedelta(days=int(refd))).date() if pd.notna(refd) else None
            rows.append({"signal": name, "top_date": d.date(), "top_price": round(p), "prior_cycle_peak_used": ref_peak,
                         "value_on_top_day": round(float(x.get(d)), 3) if pd.notna(x.get(d)) else None,
                         "flagged_in_window(-120d..+30d)": bool(len(fired)),
                         "first_flag": fired[0].date() if len(fired) else None,
                         "days_from_top": (fired[0] - d).days if len(fired) else None,
                         "price_at_first_flag": round(float(px.get(fired[0]))) if len(fired) else None,
                         "firing_since": ep_start[fired[0]].date() if len(fired) else None,
                         "price_when_firing_began": round(float(px.get(ep_start[fired[0]]))) if len(fired) else None})
        # false-alarm episodes since 2016 (episodes >30 days apart; false = no top within -120..+30)
        o = on[on.index >= "2016-01-01"]; days = o[o].index
        eps = []
        for d in days:
            if eps and (d - eps[-1][1]).days <= 30: eps[-1][1] = d
            else: eps.append([d, d])
        false = [e for e in eps if not any(e[0] <= t + pd.Timedelta(days=30) and e[1] >= t - pd.Timedelta(days=120) for t, _ in tops)]
        fa.append({"signal": name, "episodes_since_2016": len(eps), "false_alarm_episodes": len(false),
                   "false_alarm_starts": "; ".join(str(e[0].date()) for e in false)})
    pk = pd.DataFrame([{"cycle_peak_date": a.date(), "peak_price": round(b, 2), "confirmed_on": c.date()} for a, b, c in peaks])
    return pd.DataFrame(rows), pd.DataFrame(fa), pk, tops


def main():
    t0 = time.time()
    raw = load_raw_v5(early=False)
    P = build_panel_v5(raw)
    E = Engine(P, lt_rule="age365"); V = compute_v6(P)   # pinned: reproduces v6.0 numbers (pre leap-day fix)
    _G["E"], _G["V"] = E, V
    last = E.dates[-1]
    print(f"panel {len(E.dates)} days x {len(E.assets)} assets; last day {last.date()}", flush=True)

    sc, fa, pk, tops = per_cycle_scores(raw["cm_cycle"], last)
    sc.to_csv(OUT / "per_cycle_top_signal_scores.csv", index=False)
    fa.to_csv(OUT / "top_signal_false_alarms.csv", index=False)
    pk.to_csv(OUT / "confirmed_cycle_peaks.csv", index=False)

    cbp = pd.Series(E.close_v[:, E.assets.index("BTC")], index=E.dates)
    ev_bt = [e for e in zigzag(cbp[cbp.index >= START], 0.5, 1.0) if "unconfirmed" not in e[2]]
    snaps = sorted({pd.Timestamp(f"{y}-12-31") for y in range(WF_FIRST - 1, last.year)} | {pd.Timestamp("2021-12-31")})
    wf_rows, split_rows, sched_rows, prox_rows = [], [], [], []
    for seed in SEEDS:
        base = [dict(p, alt_max=0.0) for p in R5.sample(N, seed)]
        cands = {"v5 cycle-only": base, "v6 cycle-only": sample6(base, seed)}
        for model, params in cands.items():
            ens = R5.ensemble if model.startswith("v5") else ensemble6
            print(f"[{time.time()-t0:5.0f}s] seed {seed} {model}: {len(params)} candidates", flush=True)
            evs = evaluate([(model, p, START, None, snaps) for p in params])
            for wf_start in (f"{WF_FIRST}-01-01", "2020-01-01"):
                sched = []
                for y in range(int(wf_start[:4]), last.year + 1):
                    cut = pd.Timestamp(f"{y-1}-12-31")
                    objs = np.array([objective(**{k: e["snapshots"][cut][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
                    ch = ens([params[j] for j in np.argsort(-objs)[:TOPK]])
                    ch["alt_max"] = 0.0
                    sched.append((f"{y}-01-01", ch))
                    if wf_start.startswith(str(WF_FIRST)):
                        sched_rows.append({"seed": seed, "model": model, "trade_year": y, "fit": f"{START}..{cut.date()}",
                                           **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in ch.items()}})
                r = E.run(MODELS[model](V, E.assets, sched, E.dates), wf_start)
                wf_rows.append({"seed": seed, "model": model, "wf_start": wf_start, **summ(r, f"WF {model}", E)})
                if wf_start.startswith(str(WF_FIRST)):
                    tag = model.split()[0]
                    R5.trade_table(r).to_csv(OUT / f"trades_wf{WF_FIRST}_{tag}_seed{seed}.csv", index=False)
                    pr = R5.proximity(r, ev_bt, E)
                    if len(pr):
                        pr.insert(0, "model", model); pr.insert(0, "seed", seed); prox_rows.append(pr)
            # static split: train 2016-03..2021 -> pick on validation 2022-23 -> holdout 2024.. (run once)
            tr = pd.Timestamp("2021-12-31")
            objs = np.array([objective(**{k: e["snapshots"][tr][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
            top = list(np.argsort(-objs)[:25])
            cl = [params[j] for j in top] + [ens([params[j] for j in top[:TOPK]])]
            val = evaluate([(model, p, "2022-01-01", "2023-12-31", ()) for p in cl])
            best = cl[int(np.argmax([objective(**v["final"]) for v in val]))]
            for per, (s, e) in {"train": (START, "2021-12-31"), "validation": ("2022-01-01", "2023-12-31"),
                                "holdout": ("2024-01-01", None)}.items():
                rr = E.run(MODELS[model](V, E.assets, [(s, best)], E.dates), s, e)
                split_rows.append({"seed": seed, "period": per, "model": model, **summ(rr, model, E)})
                if per == "holdout":
                    R5.trade_table(rr).to_csv(OUT / f"trades_holdout_{model.split()[0]}_seed{seed}.csv", index=False)
            json.dump(best, open(OUT / f"static_split_chosen_{model.split()[0]}_seed{seed}.json", "w"), indent=1, default=str)

    ref_rows = []
    for s, e, per in [(f"{WF_FIRST}-01-01", None, "wf2019"), ("2020-01-01", None, "wf2020"),
                      ("2016-03-01", "2021-12-31", "train"), ("2022-01-01", "2023-12-31", "validation"), ("2024-01-01", None, "holdout")]:
        for name, strat in [("Buy&hold BTC", BuyHold({"BTC": 1.0})),
                            ("Fixed textbook rule (v5 thresholds, no fitting)", CycleAltStrategy(V, E.assets, [(s, V5_DEFAULT)], E.dates)),
                            ("Fixed v6 rule (round-number thresholds, no fitting)", CycleV6Strategy(V, E.assets, [(s, V6_DEFAULT)], E.dates)),
                            ("PERFECT HINDSIGHT (unattainable)", Oracle(E.dates, ev_bt))]:
            r = E.run(strat, s, e)
            ref_rows.append({"period": per, **summ(r, name, E)})
            if per == "wf2019" and name.startswith("Fixed"):
                R5.trade_table(r).to_csv(OUT / f"trades_wf2019_{'fixed_v5' if 'v5' in name else 'fixed_v6'}.csv", index=False)
    refs = pd.DataFrame(ref_rows); refs.to_csv(OUT / "references.csv", index=False)
    wf = pd.DataFrame(wf_rows); wf.to_csv(OUT / "walkforward_all_seeds.csv", index=False)
    sp = pd.DataFrame(split_rows); sp.to_csv(OUT / "split_all_seeds.csv", index=False)
    pd.DataFrame(sched_rows).to_csv(OUT / "walkforward_schedules.csv", index=False)
    if prox_rows: pd.concat(prox_rows).to_csv(OUT / "cycle_trade_proximity_wf2019.csv", index=False)
    json.dump({"data_last_day": str(last.date()), "N": N, "seeds": SEEDS, "runtime_s": round(time.time() - t0)},
              open(OUT / "run_info.json", "w"), indent=1)
    print(f"done {time.time()-t0:.0f}s", flush=True)
    import report_v6
    report_v6.main()   # writes results/v6/summary_v6.md from the CSVs above


if __name__ == "__main__":
    main()
