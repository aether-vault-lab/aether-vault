"""Builds results/v6/summary_v6.md from the CSVs written by run_v6.py (no new numbers are invented here;
the only extra computation is the max v6 Top score per year for the walk-forward schedules)."""
from __future__ import annotations
import json, sys
import numpy as np
import pandas as pd
import config as C
from run_v5 import md_table

OUT = C.RESULTS / "v6" / "v6.0"
COLS = ["cagr_after_tax", "end_value_after_tax", "btc_equiv_after_tax", "max_drawdown", "trades", "taxes_paid_during",
        "tax_due_if_liquidated_at_end"]


def pct(x): return f"{100 * x:.1f}%"
def usd(x): return f"${x:,.0f}"


def fmt(df):
    d = df.copy()
    for c in d.columns:
        if c in ("cagr_after_tax", "max_drawdown"): d[c] = d[c].map(pct)
        elif c in ("end_value_after_tax", "taxes_paid_during", "tax_due_if_liquidated_at_end"): d[c] = d[c].map(usd)
        elif c == "btc_equiv_after_tax": d[c] = d[c].map(lambda v: f"{v:.3f}")
        elif c == "trades": d[c] = d[c].map(lambda v: f"{v:g}")
    return d


def block(df, keys):
    rows = []
    for k, g in df.groupby(keys, sort=False):
        for r in g.itertuples():
            rows.append({**dict(zip(keys, k if isinstance(k, tuple) else (k,))), "seed": r.seed, **{c: getattr(r, c) for c in COLS}})
        rows.append({**dict(zip(keys, k if isinstance(k, tuple) else (k,))), "seed": "mean", **{c: g[c].mean() for c in COLS}})
    return fmt(pd.DataFrame(rows))


def top_score_diag():
    from data_v5 import load_raw_v5, build_panel_v5
    from strategy_v6 import compute_v6, CycleV6Strategy
    from engine import Engine
    P = build_panel_v5(load_raw_v5()); V = compute_v6(P); E = Engine(P, lt_rule="age365")
    s = pd.read_csv(OUT / "walkforward_schedules.csv"); s = s[s.model.str.startswith("v6")]
    rows = []
    for seed, g in s.groupby("seed"):
        sched = []
        for r in g.itertuples():
            p = {k: v for k, v in r._asdict().items() if k not in ("Index", "seed", "model", "trade_year", "fit")}
            p["reentry_up"] = None if pd.isna(p["reentry_up"]) else p["reentry_up"]
            sched.append((f"{r.trade_year}-01-01", p))
        st = CycleV6Strategy(V, E.assets, sched, E.dates)
        for y in sorted(g.trade_year):
            i0 = E.dates.searchsorted(pd.Timestamp(f"{y}-01-01")); i1 = E.dates.searchsorted(pd.Timestamp(f"{y}-12-31"), side="right")
            if i0 >= len(E.dates): continue
            k = max(j for j, x in enumerate(st.sets) if x[0] <= i0)
            T = st.sets[k][2][i0:i1]; j = int(np.argmax(T))
            rows.append({"seed": seed, "year": y, "first_tier_top_th": round(st.sets[k][1]["top_th"], 3),
                         "max_v6_TopScore": round(float(T[j]), 3), "on": E.dates[i0 + j].date()})
    return pd.DataFrame(rows)


def main():
    info = json.load(open(OUT / "run_info.json"))
    wf = pd.read_csv(OUT / "walkforward_all_seeds.csv"); sp = pd.read_csv(OUT / "split_all_seeds.csv")
    refs = pd.read_csv(OUT / "references.csv"); sc = pd.read_csv(OUT / "per_cycle_top_signal_scores.csv")
    fa = pd.read_csv(OUT / "top_signal_false_alarms.csv"); pk = pd.read_csv(OUT / "confirmed_cycle_peaks.csv")
    last = info["data_last_day"]
    w19 = wf[wf.wf_start == "2019-01-01"]; w20 = wf[wf.wf_start == "2020-01-01"]
    ho = sp[sp.period == "holdout"]

    # ---- acceptance rule ----
    acc = []
    for seed in info["seeds"]:
        a = {"seed": seed}
        for tag, df in (("wf2019", w19), ("holdout", ho)):
            v5 = df[(df.seed == seed) & (df.model == "v5 cycle-only")].iloc[0]; v6 = df[(df.seed == seed) & (df.model == "v6 cycle-only")].iloc[0]
            a[f"{tag}_v5_cagr"] = pct(v5.cagr_after_tax); a[f"{tag}_v6_cagr"] = pct(v6.cagr_after_tax)
            a[f"{tag}_v6_beats_v5"] = "yes" if v6.cagr_after_tax > v5.cagr_after_tax + 1e-9 else ("tie" if abs(v6.cagr_after_tax - v5.cagr_after_tax) < 1e-9 else "no")
            a[f"{tag}_v6_dd_not_worse"] = "yes" if v6.max_drawdown <= v5.max_drawdown + 1e-9 else "no"
        acc.append(a)
    acc = pd.DataFrame(acc)
    n = len(acc); need = n // 2 + 1
    wins_wf = int((acc.wf2019_v6_beats_v5 == "yes").sum()); wins_ho = int((acc.holdout_v6_beats_v5 == "yes").sum())
    dd_ok = bool((acc.wf2019_v6_dd_not_worse == "yes").all() and (acc.holdout_v6_dd_not_worse == "yes").all())
    passed = wins_wf >= need and wins_ho >= need and dd_ok
    verdict = (f"**{'PASS' if passed else 'FAIL'}.** v6 beat v5 after tax in {wins_wf}/{n} seeds walk-forward and "
               f"{wins_ho}/{n} seeds on the holdout (needs >= {need} in both); drawdown not worse in every seed and period: "
               f"{'yes' if dd_ok else 'no'}.")

    # ---- per-cycle top-signal scorecard ----
    sc["cell"] = [(("%+dd @ $%s" % (d, f"{p:,.0f}")) + (f" (firing since {fs} @ ${fp:,.0f})" if str(fs) < str(ff) else "")) if f else "-"
                  for f, d, p, ff, fs, fp in zip(sc["flagged_in_window(-120d..+30d)"], sc["days_from_top"].fillna(0),
                                                 sc["price_at_first_flag"].fillna(0), sc["first_flag"].astype(str),
                                                 sc["firing_since"].astype(str), sc["price_when_firing_began"].fillna(0))]
    sc["col"] = sc["top_date"] + " ($" + sc["top_price"].map(lambda v: f"{v:,.0f}") + "; ref peak " + sc["prior_cycle_peak_used"].astype(str) + ")"
    piv = sc.pivot(index="signal", columns="col", values="cell").reindex(list(dict.fromkeys(sc.signal)))
    piv = piv.merge(fa.set_index("signal")[["episodes_since_2016", "false_alarm_episodes"]], left_index=True, right_index=True).reset_index()
    four = ["2017-12-16", "2021-04-13", "2021-11-08", "2025-10-06"]
    hits4 = sc[sc.top_date.isin(four)].groupby("signal")["flagged_in_window(-120d..+30d)"].sum().astype(int)
    piv.insert(1, "of_4_main_tops_flagged", piv["signal"].map(hits4))

    # ---- trades around the 2021 and 2025 tops ----
    tr = []
    for seed in info["seeds"]:
        for model in ("v5", "v6"):
            d = pd.read_csv(OUT / f"trades_wf2019_{model}_seed{seed}.csv")
            d = d[d.action != "TAX PAYMENT"]
            for win, (a, b) in {"2021 tops": ("2020-10-01", "2022-12-31"), "2025 top": ("2024-01-01", last)}.items():
                x = d[(d.date >= a) & (d.date <= b)]
                for r in x.itertuples():
                    tr.append({"window": win, "model": f"{model} WF2019", "seed": seed, "date": r.date, "action": r.action,
                               "btc_price": f"${r.price:,.0f}", "usd": usd(r.usd_amount), "reason": r.reason_signals.split("|")[0].strip()})
                if x.empty:
                    tr.append({"window": win, "model": f"{model} WF2019", "seed": seed, "date": "-", "action": "no trades",
                               "btc_price": "", "usd": "", "reason": ""})
    tr = pd.DataFrame(tr).sort_values(["window", "model", "seed", "date"], kind="stable")
    hop = []
    for seed in info["seeds"]:
        d = pd.read_csv(OUT / f"trades_holdout_v6_seed{seed}.csv"); d = d[d.action != "TAX PAYMENT"]
        for r in d.itertuples():
            hop.append({"seed": seed, "date": r.date, "action": r.action, "btc_price": f"${r.price:,.0f}", "usd": usd(r.usd_amount),
                        "reason": r.reason_signals.split("|")[0].strip()})
    hop = pd.DataFrame(hop)
    diag = top_score_diag(); diag.to_csv(OUT / "wf_v6_max_topscore_by_year.csv", index=False)

    ref_tab = fmt(refs[refs.period.isin(["wf2019", "wf2020", "holdout"])][["period", "strategy", "start", "end"] + COLS])
    L = [f"# Aether Vault v6 cycle layer: results (data through {last})", "",
         f"Generated by `src/run_v6.py {info['N']} {','.join(map(str, info['seeds']))}` + `src/report_v6.py` (runtime {info['runtime_s']} s). "
         f"{info['N']} random settings per model per seed (not reduced), seeds {info['seeds']}. $10k start. Fees {C.FEE:.2%} + "
         f"{C.SLIPPAGE:.2%} slippage, next-day-open fills, T-bill yield on cash, US tax (ST {C.ST_RATE:.0%} / LT {C.LT_RATE:.1%}, lots, "
         "netting, carry-forward, paid each January). After-tax value = liquidate on the last day and pay that year's tax. "
         "BTC-equivalent = after-tax USD / BTC close on the last day.", "",
         "v5 cycle-only was re-run inside this script with the identical v5 code and candidate draws; every v5 number below "
         "matches `results/v5/` exactly. Paired design: each v6 candidate = the same v5 candidate + extra draws for the v6 settings.", "",
         "## Acceptance rule (v6 must beat v5 out-of-sample after tax in most seeds, without worse drawdown)", "", verdict, "",
         md_table(acc), "",
         f"## Walk-forward 2019-01-01 -> {last} (yearly refit, fit window 2016-03-01 -> Dec 31 before each year)", "",
         md_table(block(w19, ["model"])), "",
         f"## Walk-forward 2020-01-01 -> {last} (secondary)", "", md_table(block(w20, ["model"])), "",
         f"## Static split: train 2016-03-01 -> 2021-12-31, validate 2022-01-01 -> 2023-12-31, holdout 2024-01-01 -> {last} (run once)", "",
         md_table(block(sp, ["period", "model"])), "",
         "## References (no fitting)", "", md_table(ref_tab), "",
         "The fixed v6 rule uses round-number thresholds (pp 0.7, dk 1.0, pct 0.98, bottom confluence 2) that I chose AFTER seeing "
         "v5's misses and this data, so its walk-forward result is not out-of-sample evidence.", "",
         "## Trades around the 2021 and 2025 tops (walk-forward 2019 runs)", "", md_table(tr), "",
         "## v6 holdout trades (static split, 2024-01-01 ->)", "",
         md_table(hop) if len(hop) else "none", "",
         "## Why the fitted v6 did not act in 2024-2025: max v6 Top score per year vs its first sell tier", "", md_table(diag), "",
         "## Per-cycle top-signal scorecard (fixed round-number thresholds; prior-cycle info only)", "",
         "Cell = first flag within 120 days before to 30 days after the hindsight top: days from the top and BTC price that day; "
         "'-' = not flagged. When the signal was already firing before the window opened, the start of that firing episode is shown. 'ref peak' = the previous confirmed cycle peak each signal is scaled by on the top day. "
         "False alarms = firing episodes since 2016 with no hindsight top within -120..+30 days (2019-06-26 counts as a top here).", "",
         md_table(piv.fillna("-")), "",
         "Confirmed cycle peaks (ATH followed by a >= 50% close-to-close drawdown; usable only from the confirmation day):", "",
         md_table(pk), "",
         "## Caveats", "",
         "* Only 4 main tops (2017-12, 2021-04, 2021-11, 2025-10) and 3 bottoms since 2016; the cycle-peak reference changes only "
         "when a peak is confirmed, so each v6 'adaptive' signal has effectively 3-4 independent observations.",
         "* Coin Metrics Community data (price, market cap, MVRV, supply, issuance, fees) is restated after the fact; realized cap "
         "(market cap / MVRV) and the LTH proxy inherit that. Values used here are today's vintage, not what was published then.",
         "* The LTH-spending proxy is 30-day realized-cap growth, not a true long-term-holder metric (age-banded supply, SOPR, "
         "coin-days-destroyed are not in the free data in `history/`).",
         "* Overfitting: the divergence signal and family design were chosen after seeing that v5 missed Nov 2021 and Oct 2025. "
         "The scorecard is therefore partly in-sample for the design, even though each signal only uses prior data.",
         "* 'Drift rebalance' trades are the v5 engine's >10% drift rule acting on a partial position, not top/bottom signals.",
         "* On the first day of a run the initial buy and a same-day top tranche are merged into one BUY (label shows the tranche reason).",
         ]
    (OUT / "summary_v6.md").write_text("\n".join(L) + "\n")
    print(verdict)


if __name__ == "__main__":
    sys.path.insert(0, str(C.ROOT / "src"))
    main()
