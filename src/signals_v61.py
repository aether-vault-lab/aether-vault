"""Aether Vault v6.1 indicator library: every indicator available in history/, point-in-time.

Raw indicators (floats) -> boolean "primitives" at a few round-number thresholds (not fitted).
Publication lags: Coin Metrics +1 day (both CM files), FRED +2 days, F&G / Deribit / candles same day
(see config.LAGS). With P built `asof` a date, nothing published later is used.

No diminishing-returns assumption: no primitive scales thresholds down cycle over cycle. The v6.0
decaying-threshold family (dk_*) is dropped. Fraction-of-previous-peak (pp_*) is kept: it rescales to
the last confirmed peak whether that peak was bigger or smaller (no decay factor is applied).
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from config import HIST, LAGS
from data import _avail
from data_v5 import load_raw_v5
from cycle import cycle_signals
from cycle_v6 import v6_features, base_metrics


def load_raw_v61():
    raw = load_raw_v5(early=False)
    cm = pd.read_csv(HIST / "coinmetrics_BTC.csv", parse_dates=["date"]).set_index("date")
    raw["adr"] = cm["AdrActCnt"].replace(0, np.nan).dropna()
    raw["txcnt"] = cm["TxCnt"].replace(0, np.nan).dropna()
    return raw


def raw_indicators(P, raw) -> pd.DataFrame:
    idx, asof = P["index"], P.get("asof")
    ext = P["ext"]
    s = cycle_signals(P["cm"], ext, idx, asof=asof)
    f, _ = v6_features(P["cm"], idx, asof=asof)
    X = pd.DataFrame(index=idx)
    for k in ["mvrv", "mvrv_z", "mayer", "wma200_ratio", "pi_ratio", "puell", "dd_ath", "fng", "funding_ann",
              "days_since_halving", "days_to_halving"]:
        X[k] = s[k]
    for k in [c for c in f.columns if c.startswith(("pp_", "pct_", "div_"))] + ["lth_proxy"]:
        X[k] = f[k]
    # --- Coin Metrics extras (lag 1) ---
    bm = base_metrics(P["cm"], asof)
    X["rcap_g30"] = bm["rcap_mom"].reindex(idx.union(bm.index)).ffill(limit=3).reindex(idx)
    c = P["cm"].copy(); c.index = c.index + pd.Timedelta(days=1)
    if asof is not None: c = c[c.index <= asof]
    hr = c["HashRate"]
    rib = hr.rolling(30, min_periods=30).mean() / hr.rolling(60, min_periods=60).mean()
    rib_rec = (rib > 1) & (rib.shift(1) <= 1) | ((rib > 1) & (rib.rolling(30, min_periods=1).min() < 1))
    X["hash_ribbon"] = rib.reindex(idx.union(rib.index)).ffill(limit=3).reindex(idx)
    X["hash_recover"] = rib_rec.astype(float).where(rib.notna()).reindex(idx.union(rib.index)).ffill(limit=3).reindex(idx)
    for k in ("ex_in", "ex_out"):
        X[k] = _avail(raw[k], LAGS["onchain_flows"], idx, asof, ffill_limit=3)
    X["ex_in_ratio"] = X["ex_in"].rolling(30, min_periods=20).mean() / X["ex_in"].rolling(365, min_periods=200).mean()
    X["ex_netflow30"] = (X["ex_in"] - X["ex_out"]).rolling(30, min_periods=20).sum()
    X["ex_sply_chg90"] = ext["ex_sply"] / ext["ex_sply"].shift(90) - 1
    for k in ("adr", "txcnt"):
        v = _avail(raw[k], LAGS["onchain_flows"], idx, asof, ffill_limit=3)
        X[f"{k}_ratio"] = v.rolling(30, min_periods=20).mean() / v.rolling(365, min_periods=200).mean()
    X = X.drop(columns=["ex_in", "ex_out"])
    # --- derivatives / flow ---
    X["taker_ratio14"] = _avail(raw["taker_ratio"], LAGS["taker"], idx, asof, ffill_limit=3).rolling(14, min_periods=10).mean()
    # --- macro ---
    X["dtb3"] = ext["dtb3"]; X["dtb3_chg90"] = ext["dtb3"] - ext["dtb3"].shift(90)
    X["dgs10_chg90"] = ext["dgs10"] - ext["dgs10"].shift(90); X["curve"] = ext["dgs10"] - ext["dtb3"]
    # --- price / trend / momentum / volume (Coinbase BTC daily close) ---
    px = P["close"]["BTC"]
    for n in (20, 50, 100, 200):
        X[f"px_sma{n}"] = px / px.rolling(n, min_periods=n).mean()
    X["sma50_slope20"] = px.rolling(50, min_periods=50).mean().pct_change(20)
    for n in (14, 30, 90):
        X[f"ret{n}"] = px / px.shift(n) - 1
    hi180, lo180 = px.rolling(180, min_periods=60).max(), px.rolling(180, min_periods=60).min()
    hi365, lo365 = px.rolling(365, min_periods=120).max(), px.rolling(365, min_periods=120).min()
    X["dd180"] = 1 - px / hi180; X["up180"] = px / lo180 - 1
    X["dd365"] = 1 - px / hi365; X["run365"] = hi365 / lo365
    dv = (px * P["volume"]["BTC"])
    X["vol_ratio"] = dv.rolling(30, min_periods=20).mean() / dv.rolling(365, min_periods=200).mean()
    # --- breadth / alt season (whole Coinbase universe incl. delisted, point-in-time) ---
    cl = P["close"].drop(columns=["BTC"])
    age = P["traded"].drop(columns=["BTC"]).cumsum()
    sma50 = cl.rolling(50, min_periods=40).mean()
    elig = (age >= 60) & cl.notna() & sma50.notna()
    n_el = elig.sum(axis=1)
    X["breadth50"] = ((cl > sma50) & elig).sum(axis=1).div(n_el.where(n_el >= 5))
    if "ETH" in P["close"]:
        eb = P["close"]["ETH"] / px
        X["ethbtc_ret90"] = eb / eb.shift(90) - 1
    return X


# name: (column, op, threshold). Round-number thresholds, NOT fitted. Families noted for reporting.
TOP_PRIMS = {
    # valuation
    "mvrv>=2.5": ("mvrv", ">=", 2.5), "mvrv>=3.0": ("mvrv", ">=", 3.0), "mvrv>=3.7": ("mvrv", ">=", 3.7),
    "mvrv_z>=3": ("mvrv_z", ">=", 3), "mvrv_z>=5": ("mvrv_z", ">=", 5), "mvrv_z>=7": ("mvrv_z", ">=", 7),
    "mayer>=1.6": ("mayer", ">=", 1.6), "mayer>=2.0": ("mayer", ">=", 2.0), "mayer>=2.4": ("mayer", ">=", 2.4),
    "puell>=2": ("puell", ">=", 2), "puell>=3": ("puell", ">=", 3), "puell>=4": ("puell", ">=", 4),
    "pi_ratio>=0.9": ("pi_ratio", ">=", 0.9), "pi_cross": ("pi_ratio", ">=", 1.0),
    "wma200x>=3": ("wma200_ratio", ">=", 3.0),
    # relative to previous confirmed cycle peak / rolling percentile / divergence
    "pp_mvrv>=0.6": ("pp_mvrv", ">=", 0.6), "pp_mvrv>=0.7": ("pp_mvrv", ">=", 0.7), "pp_mvrv>=0.8": ("pp_mvrv", ">=", 0.8),
    "pp_mvrv_z>=0.6": ("pp_mvrv_z", ">=", 0.6), "pp_mvrv_z>=0.8": ("pp_mvrv_z", ">=", 0.8),
    "pp_mayer>=0.6": ("pp_mayer", ">=", 0.6), "pp_mayer>=0.8": ("pp_mayer", ">=", 0.8),
    "pp_puell>=0.6": ("pp_puell", ">=", 0.6), "pp_puell>=0.8": ("pp_puell", ">=", 0.8),
    "pct4y_mvrv>=0.95": ("pct_mvrv", ">=", 0.95), "pct4y_mvrv>=0.98": ("pct_mvrv", ">=", 0.98),
    "pct4y_mayer>=0.98": ("pct_mayer", ">=", 0.98), "pct4y_mvrv_z>=0.98": ("pct_mvrv_z", ">=", 0.98),
    "div_mvrv>=0.5": ("div_mvrv", ">=", 0.5), "div_mvrv_z>=0.5": ("div_mvrv_z", ">=", 0.5),
    # on-chain activity / spending / exchange flows
    "rcap_g30>=0.10": ("rcap_g30", ">=", 0.10), "rcap_g30>=0.20": ("rcap_g30", ">=", 0.20),
    "lth_proxy>=0.7": ("lth_proxy", ">=", 0.7),
    "ex_in_ratio>=1.5": ("ex_in_ratio", ">=", 1.5), "ex_in_ratio>=2.0": ("ex_in_ratio", ">=", 2.0),
    "ex_netflow30>0": ("ex_netflow30", ">", 0.0), "ex_sply_up90>=5%": ("ex_sply_chg90", ">=", 0.05),
    "adr_ratio>=1.3": ("adr_ratio", ">=", 1.3), "txcnt_ratio>=1.3": ("txcnt_ratio", ">=", 1.3),
    # sentiment / derivatives / flow
    "fng>=80": ("fng", ">=", 80), "fng>=90": ("fng", ">=", 90),
    "funding>=30%": ("funding_ann", ">=", 0.30), "funding>=50%": ("funding_ann", ">=", 0.50),
    "taker14>=0.55": ("taker_ratio14", ">=", 0.55),
    # macro
    "dtb3_up90>=0.5": ("dtb3_chg90", ">=", 0.5), "dgs10_up90>=0.5": ("dgs10_chg90", ">=", 0.5), "curve<0": ("curve", "<", 0.0),
    # trend / momentum / volume / breadth (froth)
    "ret90>=100%": ("ret90", ">=", 1.0), "ret90>=200%": ("ret90", ">=", 2.0), "ret30>=50%": ("ret30", ">=", 0.5),
    "px_sma200>=2": ("px_sma200", ">=", 2.0), "vol_ratio>=2": ("vol_ratio", ">=", 2.0),
    "breadth50>=0.8": ("breadth50", ">=", 0.8), "ethbtc_ret90>=50%": ("ethbtc_ret90", ">=", 0.5),
    # timing
    "halving+365..560d": ("days_since_halving", "in", (365, 560)),
    # trend-break / post-peak evidence (used alone or as gates)
    "trend_break_sma50": ("px_sma50", "<", 1.0), "trend_break_sma20": ("px_sma20", "<", 1.0),
    "mom_break_ret14<-10%": ("ret14", "<", -0.10), "sma50_rolling_over": ("sma50_slope20", "<", 0.0),
    "dd180>=20%": ("dd180", ">=", 0.20), "dd180>=30%": ("dd180", ">=", 0.30),
}
BOT_PRIMS = {
    "mvrv<1.0": ("mvrv", "<", 1.0), "mvrv<1.2": ("mvrv", "<", 1.2), "mvrv_z<0": ("mvrv_z", "<", 0.0),
    "mvrv_z<0.5": ("mvrv_z", "<", 0.5), "mayer<0.8": ("mayer", "<", 0.8), "mayer<0.7": ("mayer", "<", 0.7),
    "wma200x<1.0": ("wma200_ratio", "<", 1.0), "wma200x<1.2": ("wma200_ratio", "<", 1.2),
    "puell<0.5": ("puell", "<", 0.5), "puell<0.7": ("puell", "<", 0.7),
    "pct4y_mvrv<=0.05": ("pct_mvrv", "<=", 0.05), "pct4y_mvrv<=0.15": ("pct_mvrv", "<=", 0.15),
    "pp_mvrv<=0.3": ("pp_mvrv", "<=", 0.3),
    "dd_ath>=70%": ("dd_ath", ">=", 0.70), "dd_ath>=75%": ("dd_ath", ">=", 0.75),
    "fng<=10": ("fng", "<=", 10), "fng<=20": ("fng", "<=", 20),
    "funding<=-10%": ("funding_ann", "<=", -0.10), "funding<0": ("funding_ann", "<", 0.0),
    "hash_ribbon<1": ("hash_ribbon", "<", 1.0), "hash_recover": ("hash_recover", ">=", 1.0),
    "ex_sply_down90>=5%": ("ex_sply_chg90", "<=", -0.05), "ex_netflow30<0": ("ex_netflow30", "<", 0.0),
    "rcap_g30<0": ("rcap_g30", "<", 0.0), "adr_ratio<0.8": ("adr_ratio", "<", 0.8),
    "vol_ratio<0.6": ("vol_ratio", "<", 0.6), "breadth50<=0.15": ("breadth50", "<=", 0.15),
    "dtb3_down90>=0.5": ("dtb3_chg90", "<=", -0.5),
    "halving-600..-450d": ("days_to_halving", "in", (450, 600)),
    # recovery / trend-reclaim evidence (used alone or as gates)
    "trend_reclaim_sma50": ("px_sma50", ">=", 1.0), "trend_reclaim_sma200": ("px_sma200", ">=", 1.0),
    "mom_up_ret14>10%": ("ret14", ">", 0.10), "sma50_turning_up": ("sma50_slope20", ">", 0.0),
    "up180>=30%": ("up180", ">=", 0.30), "up180>=50%": ("up180", ">=", 0.50),
}
TOP_GATES = ["trend_break_sma50", "trend_break_sma20", "mom_break_ret14<-10%", "sma50_rolling_over"]
BOT_GATES = ["trend_reclaim_sma50", "trend_reclaim_sma200", "mom_up_ret14>10%", "sma50_turning_up"]


def _flag(x, op, th):
    if op == ">=": f = x >= th
    elif op == ">": f = x > th
    elif op == "<": f = x < th
    elif op == "<=": f = x <= th
    else: f = (x >= th[0]) & (x <= th[1])
    return (f & x.notna()).to_numpy(bool)


def primitives(X: pd.DataFrame):
    top = {n: _flag(X[c], op, th) for n, (c, op, th) in TOP_PRIMS.items()}
    bot = {n: _flag(X[c], op, th) for n, (c, op, th) in BOT_PRIMS.items()}
    return top, bot


def mechanics(X: pd.DataFrame):
    """Arrays used by the post-peak / post-bottom staging rules (all point-in-time)."""
    return {k: X[k].to_numpy(float) for k in ["px_sma20", "px_sma50", "px_sma100", "px_sma200", "dd365", "run365", "up180", "dd180", "sma50_slope20"]}


# signal families (for family voting and reporting)
_FAM_BY_COL = {
    "valuation": ["mvrv", "mvrv_z", "mayer", "wma200_ratio", "pi_ratio", "puell", "pp_mvrv", "pp_mvrv_z", "pp_mayer",
                  "pp_puell", "pct_mvrv", "pct_mayer", "pct_mvrv_z", "div_mvrv", "div_mvrv_z"],
    "onchain": ["rcap_g30", "lth_proxy", "ex_in_ratio", "ex_netflow30", "ex_sply_chg90", "adr_ratio", "txcnt_ratio",
                "hash_ribbon", "hash_recover"],
    "sentiment": ["fng"],
    "derivatives": ["funding_ann", "taker_ratio14"],
    "macro_liquidity": ["dtb3_chg90", "dgs10_chg90", "curve"],
    "trend_momentum": ["px_sma20", "px_sma50", "px_sma200", "sma50_slope20", "ret14", "ret30", "ret90", "dd180", "up180", "dd_ath"],
    "breadth_volume": ["vol_ratio", "breadth50", "ethbtc_ret90"],
    "timing": ["days_since_halving", "days_to_halving"],
}
COL_FAMILY = {c: f for f, cs in _FAM_BY_COL.items() for c in cs}
FAMILY = {**{n: COL_FAMILY[c] for n, (c, _, _) in TOP_PRIMS.items()}, **{n: COL_FAMILY[c] for n, (c, _, _) in BOT_PRIMS.items()}}
