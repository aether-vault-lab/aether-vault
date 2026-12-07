"""End-to-end research run. Usage: python3 src/run_all.py [n_samples]
Writes everything to results/. All numbers come from real downloaded data in history/."""
from __future__ import annotations
import json, sys, time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
from data import load_raw, build_panel
from features import compute_features, GROUPS, MARKET_FEATURES
from engine import Engine
from strategy import WeightedStrategy, BuyHold, SMATrend
from metrics import summarize
from optimize import sample_params, mask, objective, ensemble, evaluate_many

N = int(sys.argv[1]) if len(sys.argv) > 1 else 500
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 42
TOPK = 10
OUT = C.RESULTS if SEED == 42 else C.RESULTS / f"seed_{SEED}"
OUT.mkdir(exist_ok=True)

VARIANTS = {
    "price_only": (["price"], True),
    "price+onchain(MVRV)": (["price", "onchain"], True),
    "price+sentiment(F&G)": (["price", "sentiment"], True),
    "price+derivs(funding)": (["price", "derivs"], True),
    "price+macro(10y)": (["price", "macro"], True),
    "price+whale(flows)": (["price", "whale"], True),
    "whale_only": (["whale"], True),
    "all_indicators": (list(GROUPS), True),
    "all_indicators_btc_only(no alts)": (list(GROUPS), False),
}


def benchmarks(E, F, start, end=None):
    rows, curves = [], {}
    for name, s in [("Buy&hold BTC", BuyHold({"BTC": 1.0})),
                    ("Buy&hold 80/20 BTC/ETH", BuyHold({"BTC": 0.8, "ETH": 0.2})),
                    ("BTC 200-day trend (in/out)", SMATrend(F))]:
        r = E.run(s, start, end)
        rows.append(summarize(r, name)); curves[name] = r
    return rows, curves


def main():
    t0 = time.time()
    raw = load_raw(); P = build_panel(raw); F = compute_features(P); E = Engine(P)
    last = P["index"][-1]
    years_end = [pd.Timestamp(f"{y}-12-31") for y in range(C.WF_FIRST_YEAR - 1, last.year)]
    snaps = sorted(set(years_end + [pd.Timestamp(C.TRAIN_END)]))
    base = sample_params(N, seed=SEED)
    report = {"data_last_day": str(last.date()), "n_samples": N, "variants": {}}
    wf_rows, wf_curves, weights_rows = [], {}, []
    split_rows = []

    for vname, (groups, alts) in VARIANTS.items():
        params = [mask(p, groups, alts) for p in base]
        print(f"[{time.time()-t0:5.0f}s] variant {vname}: evaluating {N} candidates {C.BT_START}..{last.date()}")
        evals = evaluate_many(E, F, params, C.BT_START, None, snaps)

        # ---- walk-forward: params for year Y chosen only from performance through Dec 31 of Y-1 ----
        schedule = []
        for y in range(C.WF_FIRST_YEAR, last.year + 1):
            cut = pd.Timestamp(f"{y-1}-12-31")
            objs = np.array([objective(**{k: e["snapshots"][cut][k] for k in ("after_tax", "years", "trades", "maxdd")})
                             for e in evals])
            top = np.argsort(-objs)[:TOPK]
            chosen = ensemble([params[j] for j in top])
            schedule.append((f"{y}-01-01", chosen))
            weights_rows.append({"variant": vname, "trade_year": y, "fit_window": f"{C.BT_START}..{cut.date()}",
                                 "best_train_objective": round(float(objs[top[0]]), 4),
                                 **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in chosen.items()}})
        wf_start = f"{C.WF_FIRST_YEAR}-01-01"
        r = E.run(WeightedStrategy(F, E.assets, schedule, P["index"]), wf_start)
        wf_rows.append(summarize(r, f"WF {vname}")); wf_curves[vname] = r
        report["variants"][vname] = {"schedule": schedule}

        # ---- static split: fit on train, pick on validation, touch holdout once ----
        tr = pd.Timestamp(C.TRAIN_END)
        objs = np.array([objective(**{k: e["snapshots"][tr][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evals])
        top = list(np.argsort(-objs)[:25])
        cands = [params[j] for j in top] + [ensemble([params[j] for j in top[:TOPK]])]
        val = evaluate_many(E, F, cands, "2022-01-01", C.VAL_END)
        vobj = [objective(**v["final"]) for v in val]
        best = cands[int(np.argmax(vobj))]
        for per, (s, e) in {"train": (C.BT_START, C.TRAIN_END), "validation": ("2022-01-01", C.VAL_END),
                            "holdout": ("2024-01-01", None)}.items():
            rr = E.run(WeightedStrategy(F, E.assets, [(s, best)], P["index"]), s, e)
            split_rows.append({"period": per, **summarize(rr, f"Split {vname}")})
        report["variants"][vname]["split_pick"] = best

    # benchmarks for each window
    bw, bcurves = benchmarks(E, F, f"{C.WF_FIRST_YEAR}-01-01")
    for per, (s, e) in {"train": (C.BT_START, C.TRAIN_END), "validation": ("2022-01-01", C.VAL_END),
                        "holdout": ("2024-01-01", None)}.items():
        rows, _ = benchmarks(E, F, s, e)
        split_rows += [{"period": per, **x} for x in rows]

    # tax-lot method comparison on the final WF schedule (all indicators)
    sched = report["variants"]["all_indicators"]["schedule"]
    lot_rows = []
    for lm in ["taxopt", "fifo", "mintax_now"]:
        E2 = Engine(P, lot_method=lm)
        lot_rows.append(summarize(E2.run(WeightedStrategy(F, E2.assets, sched, P["index"]), f"{C.WF_FIRST_YEAR}-01-01"),
                                  f"WF all_indicators lots={lm}"))

    wf = pd.DataFrame(wf_rows + bw); wf.to_csv(OUT / "walkforward_results.csv", index=False)
    sp = pd.DataFrame(split_rows); sp.to_csv(OUT / "split_results.csv", index=False)
    pd.DataFrame(lot_rows).to_csv(OUT / "lot_method_comparison.csv", index=False)
    pd.DataFrame(weights_rows).to_csv(OUT / "walkforward_chosen_params.csv", index=False)
    r_all = wf_curves["all_indicators"]
    pd.DataFrame(r_all["trade_log"], columns=["date", "asset", "side", "qty", "price", "cash_flow", "reason", "fees", "gain_st", "gain_lt"]) \
        .to_csv(OUT / "trades_walkforward_all_indicators.csv", index=False)

    # equity chart
    fig, ax = plt.subplots(figsize=(11, 6))
    for name, r in {**{f"WF {k}": v for k, v in wf_curves.items() if k in ("all_indicators", "price_only")}, **bcurves}.items():
        ax.plot(r["dates"], r["values"], label=name)
    ax.set_yscale("log"); ax.set_title(f"Aether Vault v4 prototype - walk-forward out-of-sample, $10k start, {C.WF_FIRST_YEAR}-01-01..{last.date()}\n(account value after taxes paid each year; data: Coinbase Exchange daily candles)")
    ax.legend(); ax.grid(alpha=.3); fig.tight_layout(); fig.savefig(OUT / "equity_walkforward.png", dpi=110)

    def to_md(df, cols):
        d = df[cols].astype(str)
        lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(r) + " |" for r in d.values.tolist()]
        return "\n".join(lines)
    cols = ["strategy", "start", "end", "end_value_after_tax", "cagr_after_tax", "cagr_pretax", "max_drawdown", "sharpe", "trades", "pct_days_no_trade", "taxes_total", "fees_and_slippage"]
    md = [f"# Aether Vault v4 prototype - backtest results",
          f"Generated {pd.Timestamp.now():%Y-%m-%d %H:%M} (box local time, America/New_York). Data through {last.date()} (UTC daily candles).",
          f"Random-search candidates per variant: {N} (seed {SEED}). Start capital $10,000. Fees {C.FEE:.2%} + slippage {C.SLIPPAGE:.2%} per trade; tax ST {C.ST_RATE:.1%} / LT {C.LT_RATE:.1%}; cash earns 3-month T-bill (FRED DTB3).",
          "", "## Walk-forward (fully out-of-sample: each year's settings were chosen only from data before that year)",
          to_md(wf, cols), "",
          "## Static split (fit 2018-03..2021, choose on 2022-2023 validation, holdout 2024..end evaluated once)",
          to_md(sp, ["period"] + cols), "", "## Tax-lot method (same WF schedule)", to_md(pd.DataFrame(lot_rows), cols), ""]
    (OUT / "summary.md").write_text("\n".join(md))
    (OUT / "chosen_params.json").write_text(json.dumps(report, indent=1, default=str))
    print("\n".join(md))
    print(f"done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
