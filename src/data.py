"""Load raw downloaded history and build a point-in-time daily panel.

build_panel(raw, asof=None): only uses records that were *published* on or before `asof`
(end of day). This is what the lookahead tests exercise.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from config import HIST, ASSETS, LAGS


def load_raw() -> dict:
    raw = {"px": {}}
    for a in ASSETS:
        f = HIST / f"coinbase_{a}.csv"
        if f.exists():
            raw["px"][a] = pd.read_csv(f, parse_dates=["date"]).set_index("date")
    raw["fng"] = pd.read_csv(HIST / "fear_greed.csv", parse_dates=["date"]).set_index("date")["fng"]
    cm = pd.read_csv(HIST / "coinmetrics_BTC.csv", parse_dates=["date"]).set_index("date")
    raw["mvrv"] = cm["CapMVRVCur"].dropna()
    raw["ex_in"] = cm["FlowInExNtv"].dropna()
    raw["ex_out"] = cm["FlowOutExNtv"].dropna()
    raw["ex_sply"] = cm["SplyExNtv"].dropna()
    bu = pd.read_csv(HIST / "binanceus_BTCUSDT.csv", parse_dates=["date"]).set_index("date")
    bu = bu[bu["volume"] > 1.0]  # drop the empty first listing day(s)
    raw["taker_ratio"] = (bu["taker_buy"] / bu["volume"]).dropna()
    raw["funding_btc"] = pd.read_csv(HIST / "funding_deribit_BTC.csv", parse_dates=["date"]).set_index("date")["funding_1d"]
    raw["dgs10"] = pd.read_csv(HIST / "fred_DGS10.csv", parse_dates=["date"]).set_index("date")["DGS10"].dropna()
    raw["dtb3"] = pd.read_csv(HIST / "fred_DTB3.csv", parse_dates=["date"]).set_index("date")["DTB3"].dropna()
    return raw


def _avail(s: pd.Series, lag: int, index: pd.DatetimeIndex, asof, ffill_limit=None) -> pd.Series:
    """Re-stamp a series at its availability date, drop anything not yet published at `asof`,
    then align to the daily index with forward fill (causal)."""
    s = s.copy()
    s.index = s.index + pd.Timedelta(days=lag)
    if asof is not None:
        s = s[s.index <= asof]
    s = s[~s.index.duplicated(keep="last")]
    return s.reindex(index.union(s.index)).ffill(limit=ffill_limit).reindex(index)


def build_panel(raw: dict, asof=None) -> dict:
    asof = pd.Timestamp(asof) if asof is not None else None
    btc = raw["px"]["BTC"]
    last = btc.index.max() if asof is None else min(btc.index.max(), asof)
    idx = pd.date_range(btc.index.min(), last, freq="D")
    close = pd.DataFrame(index=idx, columns=ASSETS, dtype=float)
    open_ = pd.DataFrame(index=idx, columns=ASSETS, dtype=float)
    for a, df in raw["px"].items():
        d = df[df.index <= last]  # a daily candle for day d is complete at end of day d
        c = d["close"].reindex(idx)
        o = d["open"].reindex(idx)
        first = d.index.min() if len(d) else None
        # fill rare missing candles causally (only after listing)
        if first is not None:
            m = idx >= first
            c[m] = c[m].ffill()
            o[m] = o[m].fillna(c.shift(1)[m])
        close[a] = c
        open_[a] = o
    ext = pd.DataFrame(index=idx)
    ext["fng"] = _avail(raw["fng"], LAGS["fng"], idx, asof, ffill_limit=3)
    ext["mvrv"] = _avail(raw["mvrv"], LAGS["mvrv"], idx, asof, ffill_limit=3)
    ext["funding_btc"] = _avail(raw["funding_btc"], LAGS["funding"], idx, asof, ffill_limit=3)
    for k in ["ex_in", "ex_out", "ex_sply"]:
        ext[k] = _avail(raw[k], LAGS["onchain_flows"], idx, asof, ffill_limit=3)
    ext["taker_ratio"] = _avail(raw["taker_ratio"], LAGS["taker"], idx, asof, ffill_limit=3)
    ext["volume_btc"] = raw["px"]["BTC"]["volume"].reindex(idx)
    ext["dgs10"] = _avail(raw["dgs10"], LAGS["fred"], idx, asof)
    ext["dtb3"] = _avail(raw["dtb3"], LAGS["fred"], idx, asof)
    return {"close": close, "open": open_, "ext": ext, "index": idx}
