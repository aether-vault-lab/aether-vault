"""v5 point-in-time panel: BTC + the full Coinbase USD universe (online and delisted coins),
optionally spliced with earlier Binance.US history ('early' mode), plus cycle signals."""
from __future__ import annotations
import json
import numpy as np
import pandas as pd
from config import HIST
from data import load_raw as load_raw_v4, _avail, LAGS

UNIV = HIST / "universe"


def load_raw_v5(early=False):
    raw = load_raw_v4()
    raw["cm_cycle"] = pd.read_csv(HIST / "coinmetrics_BTC_cycle.csv", parse_dates=["date"]).set_index("date")
    px = {"BTC": raw["px"]["BTC"]}
    for f in sorted(UNIV.glob("cb_*.csv")):
        b = f.stem[3:]
        if b == "BTC":
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date")
        df["src"] = "coinbase"
        if early and (UNIV / f"bus_{b}.csv").exists():
            bu = pd.read_csv(UNIV / f"bus_{b}.csv", parse_dates=["date"]).set_index("date")
            bu = bu[bu.index < df.index.min()]
            if len(bu):
                bu["src"] = "binanceus"
                df = pd.concat([bu, df])
        px[b] = df
    raw["px"] = px
    status = {p["base_currency"]: p["status"] for p in json.loads((UNIV / "coinbase_products.json").read_text())}
    raw["status"] = status
    return raw


def build_panel_v5(raw, asof=None, start="2015-07-20"):
    asof = pd.Timestamp(asof) if asof is not None else None
    btc = raw["px"]["BTC"]
    last = btc.index.max() if asof is None else min(btc.index.max(), asof)
    idx = pd.date_range(start, last, freq="D")
    cols = list(raw["px"].keys())
    C, O, V, T = {}, {}, {}, {}
    for a in cols:
        d = raw["px"][a]
        d = d[(d.index <= last)]
        c = d["close"].reindex(idx)
        o = d["open"].reindex(idx)
        # fill short gaps only (<=3 days), and never across a gap whose end we could not know yet
        prev_c = c.ffill(limit=3)
        o = o.where(o.notna(), prev_c.shift(1).where(prev_c.notna()))
        c = prev_c
        traded = c.notna()
        C[a], O[a], V[a], T[a] = c, o, d["volume"].reindex(idx), traded
    close, open_ = pd.DataFrame(C), pd.DataFrame(O)
    vol, traded = pd.DataFrame(V), pd.DataFrame(T)
    ext = pd.DataFrame(index=idx)
    ext["fng"] = _avail(raw["fng"], LAGS["fng"], idx, asof, ffill_limit=3)
    ext["funding_btc"] = _avail(raw["funding_btc"], LAGS["funding"], idx, asof, ffill_limit=3)
    ext["ex_sply"] = _avail(raw["ex_sply"], LAGS["onchain_flows"], idx, asof, ffill_limit=3)
    ext["dtb3"] = _avail(raw["dtb3"], LAGS["fred"], idx, asof)
    ext["mvrv"] = _avail(raw["mvrv"], LAGS["mvrv"], idx, asof, ffill_limit=3)
    ext["dgs10"] = _avail(raw["dgs10"], LAGS["fred"], idx, asof)
    return {"close": close, "open": open_, "volume": vol, "traded": traded, "ext": ext, "index": idx,
            "cm": raw["cm_cycle"], "asof": asof}
