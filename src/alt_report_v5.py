"""Re-run the walk-forward alt variants from their saved yearly schedules and summarise alt trades
(per-coin P&L, SOL trades). Writes results/v5/alt_layer_*.csv"""
import sys
import numpy as np, pandas as pd
import config as C
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v5 import compute_v5, CycleAltStrategy
from engine import Engine
from run_v5 import trade_table, VARIANTS, DISC

OUT = C.RESULTS / "v5"
S = pd.read_csv(OUT / "walkforward_schedules.csv")
meta = {"seed", "variant", "trade_year", "fit"}
out_tr, out_coin = [], []
cache = {}
for (seed, var), g in S.groupby(["seed", "variant"]):
    if "alts" not in var:
        continue
    key = VARIANTS[var][0]
    if key not in cache:
        P = build_panel_v5(load_raw_v5(early=(key == "early"))); cache[key] = (Engine(P, lt_rule="age365"), compute_v5(P))
    E, V = cache[key]
    sched = []
    for _, r in g.sort_values("trade_year").iterrows():
        p = {k: r[k] for k in g.columns if k not in meta}
        p["reentry_up"] = None if pd.isna(p["reentry_up"]) else float(p["reentry_up"])
        for k in ("smooth", "slots", "min_age", "cooldown", "min_hold"):
            p[k] = int(p[k])
        sched.append((f"{int(r.trade_year)}-01-01", p))
    res = E.run(CycleAltStrategy(V, E.assets, sched, E.dates), "2019-01-01")
    tt = trade_table(res); tt.insert(0, "variant", var); tt.insert(0, "seed", seed)
    out_tr.append(tt)
    alts = tt[(tt.asset != "BTC") & (tt.asset != "USD")]
    pc = alts.assign(flow=np.where(alts.action.str.contains("SELL"), alts.usd_amount, -alts.usd_amount)) \
             .groupby("asset").agg(trades=("action", "size"), net_usd=("flow", "sum"),
                                   realized_gain=("realized_gain_short_term", "sum"))
    pc["seed"], pc["variant"] = seed, var
    out_coin.append(pc.reset_index())
    print(seed, var, "after-tax", round(res["after_tax_value"]), "alt trades", len(alts))
trades = pd.concat(out_tr); trades.to_csv(OUT / "alt_layer_walkforward_trades.csv", index=False)
coins = pd.concat(out_coin); coins.to_csv(OUT / "alt_layer_per_coin.csv", index=False)
print(trades[trades.asset == "SOL"][["seed", "variant", "date", "action", "price", "usd_amount", "reason_signals"]].to_string())
agg = coins.groupby("asset").agg(trades=("trades", "sum"), net_usd=("net_usd", "sum")).sort_values("net_usd")
print("worst:\n", agg.head(8).to_string()); print("best:\n", agg.tail(8).to_string())
