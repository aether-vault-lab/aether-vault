"""Aether Vault v5 research run.  Usage: python3 src/run_v5.py [n_samples] [seeds comma-separated]
Writes results/v5/. Every number comes from history/ data (Coinbase, Binance.US, Coin Metrics,
alternative.me, Deribit, FRED)."""
from __future__ import annotations
import json, sys, time
import multiprocessing as mp
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v5 import compute_v5, CycleAltStrategy, Oracle, V5_DEFAULT, TOP_KEYS, BOT_KEYS
from strategy import BuyHold
from engine import Engine
from metrics import summarize
from cycle import (cycle_signals, flags, availability, zigzag, event_study, TOP_RULES, BOTTOM_RULES)
from optimize import objective

N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
SEEDS = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [42, 1, 2]
OUT = C.RESULTS / "v5"
OUT.mkdir(parents=True, exist_ok=True)
START = "2016-03-01"
WF_FIRST = 2019
TOPK = 10
DISC = {"smooth": [1, 7], "tranche": [0.2, 0.25, 0.34], "floor": [0.0, 0.2, 0.4], "cooldown": [7, 14, 30],
        "reentry_up": [None, 0.25, 0.5, 1.0], "alt_max": [0.0, 0.1, 0.2, 0.3], "slots": [1, 2, 3],
        "min_age": [30, 90], "min_dvol": [2e5, 1e6, 5e6], "min_hold": [14, 30, 60]}
CONT = {"top_th": (0.3, 0.8), "top_step": (0.05, 0.2), "bot_th": (0.3, 0.8), "enter_rs": (0.2, 0.8),
        "blowoff": (1.8, 4.0), "trail": (0.25, 0.5), "rotate_margin": (0.2, 0.8), "alt_off_top": (0.2, 0.6),
        "exit_rs": (-0.5, 0.0)}


def sample(n, seed):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        p = {}
        for k in TOP_KEYS: p[f"wt_{k}"] = 0.0 if rng.random() < 0.35 else float(rng.random())
        for k in BOT_KEYS: p[f"wb_{k}"] = 0.0 if rng.random() < 0.35 else float(rng.random())
        for k, (lo, hi) in CONT.items(): p[k] = float(rng.uniform(lo, hi))
        for k, o in DISC.items(): p[k] = o[int(rng.integers(len(o)))]
        out.append(p)
    return out


def ensemble(ps):
    q = {}
    for k in ps[0]:
        v = [p[k] for p in ps]
        q[k] = max(set(v), key=v.count) if k in DISC else float(np.mean(v))
    return q


VARIANTS = {  # name: (panel key, param transform)
    "cycle_only (BTC<->cash)": ("cb", lambda p: dict(p, alt_max=0.0)),
    "cycle+alts (Coinbase incl. delisted)": ("cb", lambda p: dict(p, alt_max=p["alt_max"] or 0.2)),
    "cycle+alts (early: Binance.US before Coinbase listing)": ("early", lambda p: dict(p, alt_max=p["alt_max"] or 0.2)),
    "alts_only on BTC hold (no cycle)": ("cb", lambda p: dict(p, **{f"wt_{k}": 0.0 for k in TOP_KEYS},
                                                              **{f"wb_{k}": 0.0 for k in BOT_KEYS},
                                                              alt_max=p["alt_max"] or 0.2)),
}

_G = {}


def _ev(args):
    key, p, start, end, snaps = args
    E, V = _G[key]
    r = E.run(CycleAltStrategy(V, E.assets, [(start, p)], E.dates), start, end, snapshots=snaps, record=False)
    yrs = (r["dates"][-1] - r["dates"][0]).days / 365.25
    return {"snapshots": r["snapshots"], "final": {"after_tax": r["after_tax_value"], "years": yrs,
                                                   "trades": r["trades"], "maxdd": r["maxdd"]}}


def evaluate(jobs):
    with mp.get_context("fork").Pool(7) as pool:
        return pool.map(_ev, jobs, chunksize=4)


def btc_equiv(res, E):
    i = len(E.dates) - 1
    px = E.close_v[i, E.assets.index("BTC")]
    return res["values"][-1] / px, res["after_tax_value"] / px


def summ(res, name, E):
    s = summarize(res, name)
    pre, post = btc_equiv(res, E)
    s["btc_equiv_pretax"] = round(pre, 4)
    s["btc_equiv_after_tax"] = round(post, 4)
    return s


def trade_table(res, rates=(C.ST_RATE, C.LT_RATE)):
    rows = []
    for d, a, side, q, px, cf, reason, fee, gst, glt in res["trade_log"]:
        kind = side
        if reason.startswith("ROTATE OUT"): kind = "ROTATE-SELL"
        elif reason.startswith("ROTATE IN"): kind = "ROTATE-BUY"
        rows.append({"date": d.date(), "asset": a, "action": kind, "quantity": q, "price": px,
                     "usd_amount": abs(cf), "fees_and_slippage": fee, "realized_gain_short_term": gst,
                     "realized_gain_long_term": glt,
                     "holding_term": ("" if side == "BUY" else "ST" if abs(glt) < 1e-9 and abs(gst) > 1e-9 else
                                      "LT" if abs(gst) < 1e-9 and abs(glt) > 1e-9 else "mixed" if abs(gst) + abs(glt) > 0 else ""),
                     "est_tax_on_trade_before_netting": gst * rates[0] + glt * rates[1], "reason_signals": reason})
    for d, yr, paid in res["tax_log"]:
        rows.append({"date": d.date(), "asset": "USD", "action": "TAX PAYMENT", "quantity": "", "price": "",
                     "usd_amount": paid, "fees_and_slippage": 0, "realized_gain_short_term": "", "realized_gain_long_term": "",
                     "holding_term": "", "est_tax_on_trade_before_netting": paid,
                     "reason_signals": f"US federal tax for tax year {yr} after ST/LT netting & carry-forward"})
    df = pd.DataFrame(rows).sort_values(["date", "action"], kind="stable")
    num = ["quantity", "price", "usd_amount", "fees_and_slippage", "realized_gain_short_term", "realized_gain_long_term",
           "est_tax_on_trade_before_netting"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce").round(8 if c == "quantity" else 2)
    return df


def proximity(res, events, E):
    """How close each cycle-layer BTC trade was to the nearest hindsight top/bottom."""
    rows = []
    ev = [(d, px, k) for d, px, k, *_ in events]
    for d, a, side, q, px, cf, reason, *_ in res["trade_log"]:
        if a != "BTC" or not reason.startswith(("CYCLE", "SAFETY")):
            continue
        want = "top" if side == "SELL" else "bottom"
        cands = [(abs((d - ed).days), ed, epx, k) for ed, epx, k in ev if k.startswith(want)]
        if not cands:
            continue
        dd, ed, epx, k = min(cands)
        rows.append({"trade_date": d.date(), "side": side, "btc_price": round(px, 2), "nearest_" + "event": k,
                     "event_date": ed.date(), "event_price": round(epx, 2), "days_from_event": (d - ed).days,
                     "price_vs_event_pct": round(100 * (px / epx - 1), 1), "reason": reason.split("|")[0].strip()})
    return pd.DataFrame(rows)


def md_table(df):
    d = df.astype(str)
    return "\n".join(["| " + " | ".join(d.columns) + " |", "|" + "---|" * len(d.columns)] +
                     ["| " + " | ".join(r) + " |" for r in d.values.tolist()])


def main():
    t0 = time.time()
    raws = {"cb": load_raw_v5(early=False), "early": load_raw_v5(early=True)}
    for key, raw in raws.items():
        P = build_panel_v5(raw)
        E = Engine(P, lt_rule="age365")   # pinned: reproduces the published v5 numbers (pre leap-day fix)
        _G[key] = (E, compute_v5(P))
    E, V = _G["cb"]
    last = E.dates[-1]
    print(f"panel {len(E.dates)} days x {len(E.assets)} assets; last day {last.date()}")
    report = {"data_last_day": str(last.date()), "assets_in_universe": len(E.assets), "N": N, "seeds": SEEDS}

    # ---------- 1. cycle-signal event study (BTC, 2012..today, textbook thresholds) ----------
    cm = raws["cb"]["cm_cycle"]
    idx = pd.date_range("2011-01-01", last)
    ext = build_panel_v5(raws["cb"], start="2011-01-01")["ext"]
    sig = cycle_signals(cm, ext, idx)
    swings = zigzag(cm["PriceUSD"][(cm.index >= "2011-01-01") & (cm.index <= last)], 0.5, 1.0)
    pd.DataFrame(swings, columns=["date", "price_usd", "type", "move_to_next_swing"]).to_csv(OUT / "btc_swings_hindsight.csv", index=False)
    ft, fb = flags(sig, TOP_RULES), flags(sig, BOTTOM_RULES)
    at, ab = availability(sig, TOP_RULES), availability(sig, BOTTOM_RULES)
    st, ht = event_study(ft, at, swings, "top", TOP_RULES)
    sb, hb = event_study(fb, ab, swings, "bottom", BOTTOM_RULES)
    es = pd.concat([st, sb]); es.to_csv(OUT / "cycle_signal_event_study.csv", index=False)
    hits = pd.concat([ht, hb]); hits.to_csv(OUT / "cycle_signal_hits_detail.csv", index=False)
    print(es.to_string())

    # hindsight events inside the backtest era (Coinbase BTC closes) for oracle + proximity
    cbp = pd.Series(E.close_v[:, E.assets.index("BTC")], index=E.dates)
    ev_bt = [e for e in zigzag(cbp[cbp.index >= START], 0.5, 1.0) if "unconfirmed" not in e[2]]

    # ---------- 2. walk-forward refits, static split, multiple seeds ----------
    snaps = sorted({pd.Timestamp(f"{y}-12-31") for y in range(WF_FIRST - 1, last.year)} | {pd.Timestamp("2021-12-31")})
    wf_rows, split_rows, sched_rows, schedules = [], [], [], {}
    for seed in SEEDS:
        base = sample(N, seed)
        for vname, (key, tf) in VARIANTS.items():
            params = [tf(p) for p in base]
            print(f"[{time.time()-t0:5.0f}s] seed {seed} {vname}")
            evs = evaluate([(key, p, START, None, snaps) for p in params])
            Ek, Vk = _G[key]
            for wf_start in (f"{WF_FIRST}-01-01", "2020-01-01"):
                sched = []
                for y in range(int(wf_start[:4]), last.year + 1):
                    cut = pd.Timestamp(f"{y-1}-12-31")
                    objs = np.array([objective(**{k: e["snapshots"][cut][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
                    top = np.argsort(-objs)[:TOPK]
                    ch = ensemble([params[j] for j in top])
                    sched.append((f"{y}-01-01", ch))
                    if wf_start.startswith(str(WF_FIRST)):
                        sched_rows.append({"seed": seed, "variant": vname, "trade_year": y, "fit": f"{START}..{cut.date()}",
                                           **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in ch.items()}})
                schedules[(seed, vname, wf_start)] = sched
                r = Ek.run(CycleAltStrategy(Vk, Ek.assets, sched, Ek.dates), wf_start)
                wf_rows.append({"seed": seed, "variant": vname, "wf_start": wf_start, **summ(r, f"WF {vname}", Ek)})
            # static split
            tr = pd.Timestamp("2021-12-31")
            objs = np.array([objective(**{k: e["snapshots"][tr][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
            top = list(np.argsort(-objs)[:25])
            cands = [params[j] for j in top] + [ensemble([params[j] for j in top[:TOPK]])]
            val = evaluate([(key, p, "2022-01-01", "2023-12-31", ()) for p in cands])
            best = cands[int(np.argmax([objective(**v["final"]) for v in val]))]
            for per, (s, e) in {"train": (START, "2021-12-31"), "validation": ("2022-01-01", "2023-12-31"),
                                "holdout": ("2024-01-01", None)}.items():
                rr = Ek.run(CycleAltStrategy(Vk, Ek.assets, [(s, best)], Ek.dates), s, e)
                split_rows.append({"seed": seed, "period": per, "variant": vname, **summ(rr, vname, Ek)})

    # ---------- 3. references: buy&hold, fixed textbook rule (no fitting), perfect hindsight ----------
    ref_rows = []
    for s, e, per in [(f"{WF_FIRST}-01-01", None, "wf2019"), ("2020-01-01", None, "wf2020"), (START, None, "full"),
                      ("2016-03-01", "2021-12-31", "train"), ("2022-01-01", "2023-12-31", "validation"), ("2024-01-01", None, "holdout")]:
        for name, strat in [("Buy&hold BTC", BuyHold({"BTC": 1.0})),
                            ("Fixed textbook cycle rule (no fitting)", CycleAltStrategy(V, E.assets, [(s, V5_DEFAULT)], E.dates)),
                            ("PERFECT HINDSIGHT BTC tops/bottoms (unattainable)", Oracle(E.dates, ev_bt))]:
            r = E.run(strat, s, e)
            ref_rows.append({"period": per, **summ(r, name, E)})
    refs = pd.DataFrame(ref_rows); refs.to_csv(OUT / "references.csv", index=False)
    wf = pd.DataFrame(wf_rows); wf.to_csv(OUT / "walkforward_all_seeds.csv", index=False)
    sp = pd.DataFrame(split_rows); sp.to_csv(OUT / "split_all_seeds.csv", index=False)
    pd.DataFrame(sched_rows).to_csv(OUT / "walkforward_schedules.csv", index=False)

    # ---------- 4. pick the sample model by a PRE-STATED rule ----------
    # rule: variant with the best mean walk-forward objective (2019 start) across seeds; within it, the
    # median-performing seed (not the best) is used for the $10k 2020 sample run.
    w19 = wf[wf.wf_start == f"{WF_FIRST}-01-01"].copy()
    w19["obj"] = [objective(r.end_value_after_tax, r.years, r.trades, r.max_drawdown) for r in w19.itertuples()]
    agg = w19.groupby("variant")[["cagr_after_tax", "max_drawdown", "trades", "btc_equiv_after_tax", "obj"]].mean().sort_values("obj", ascending=False)
    agg.to_csv(OUT / "walkforward_variant_means.csv")
    best_var = agg.index[0]
    sub = w19[w19.variant == best_var].sort_values("obj")
    med_seed = int(sub.iloc[len(sub) // 2]["seed"])
    key = VARIANTS[best_var][0]
    Ek, Vk = _G[key]
    sched = schedules[(med_seed, best_var, "2020-01-01")]
    r = Ek.run(CycleAltStrategy(Vk, Ek.assets, sched, Ek.dates), "2020-01-01")
    tt = trade_table(r); tt.to_csv(OUT / "sample_run_2020_trade_log.csv", index=False)
    bh = Ek.run(BuyHold({"BTC": 1.0}), "2020-01-01")
    prox = proximity(r, ev_bt, Ek); prox.to_csv(OUT / "sample_run_2020_cycle_trade_proximity.csv", index=False)
    i_last = len(Ek.dates) - 1
    hold = [{"asset": a, "quantity": round(q, 8), "price": round(Ek.close_v[i_last, k], 6),
             "value_usd": round(q * Ek.close_v[i_last, k], 2)} for k, (a, q) in enumerate(r["final_qty"].items()) if q > 0]
    hold.append({"asset": "USD cash", "quantity": "", "price": "", "value_usd": round(r["final_cash"], 2)})
    pd.DataFrame(hold).to_csv(OUT / "sample_run_2020_ending_holdings.csv", index=False)
    s_model, s_bh = summ(r, f"Sample: {best_var} (seed {med_seed}, WF refit yearly)", Ek), summ(bh, "Buy&hold BTC", Ek)
    for s_, res in ((s_model, r), (s_bh, bh)):
        s_["taxes_paid_during"] = round(res["taxes_paid"], 2); s_["tax_due_if_liquidated_today"] = round(res["liquidation_tax"], 2)
    pd.DataFrame([s_model, s_bh]).to_csv(OUT / "sample_run_2020_summary.csv", index=False)
    json.dump({"variant": best_var, "seed": med_seed, "schedule": sched}, open(OUT / "sample_run_2020_model.json", "w"), indent=1, default=str)
    sp_full = proximity(E.run(CycleAltStrategy(V, E.assets, [(START, V5_DEFAULT)], E.dates), START), ev_bt, E)
    sp_full.to_csv(OUT / "fixed_rule_cycle_trade_proximity_2016.csv", index=False)

    # chart
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.plot(r["dates"], r["values"], label=f"v5 sample: {best_var}")
    ax.plot(bh["dates"], bh["values"], label="Buy & hold BTC")
    orc = E.run(Oracle(E.dates, ev_bt), "2020-01-01")
    ax.plot(orc["dates"], orc["values"], label="Perfect hindsight (UNATTAINABLE)", ls="--", alpha=.6)
    ax.set_yscale("log"); ax.grid(alpha=.3); ax.legend()
    ax.set_title(f"$10k from 2020-01-01 to {last.date()} - account value (taxes paid yearly). Data: Coinbase daily candles")
    fig.tight_layout(); fig.savefig(OUT / "sample_run_2020_equity.png", dpi=110)

    cols = ["variant", "seed", "cagr_after_tax", "max_drawdown", "trades", "end_value_after_tax", "btc_equiv_after_tax"]
    md = [f"# Aether Vault v5 results (data through {last.date()}, {len(E.assets)} Coinbase assets incl. delisted)",
          f"N={N} random candidates per variant per seed; seeds {SEEDS}. $10k start. Fees {C.FEE:.2%}+{C.SLIPPAGE:.2%}; tax ST {C.ST_RATE:.0%}/LT {C.LT_RATE:.1%}.",
          "", "## Walk-forward, 2019-01-01..end, mean over seeds", md_table(agg.round(4).reset_index()),
          "", "## Walk-forward per seed", md_table(w19[cols + ["pct_days_no_trade"]]),
          "", "## Static split (train 2016-03..2021, validate 2022-23, holdout 2024..)",
          md_table(sp[["period"] + cols]),
          "", "## References", md_table(refs[["period", "strategy", "cagr_after_tax", "max_drawdown", "trades", "end_value_after_tax", "btc_equiv_after_tax"]]),
          "", "## Cycle signal event study (textbook thresholds)", md_table(es),
          "", f"## Sample run 2020-01-01..{last.date()}: {best_var}, seed {med_seed}", md_table(pd.DataFrame([s_model, s_bh]))]
    (OUT / "summary_v5.md").write_text("\n".join(md))
    print("\n".join(md[-12:]))
    print(f"done {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
