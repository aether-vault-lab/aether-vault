"""Indicator library. Every feature is causal (rolling/ewm/expanding/shift>=0 only) and
mapped to roughly [-1, +1] where + means bullish under its stated hypothesis.
Missing data -> NaN here; the strategy treats NaN market features as neutral (0).

Feature groups (used for ablation):
  price     : trend200, mom90, mom30, stretch
  onchain   : mvrv
  sentiment : fng
  derivs    : funding
  macro     : rates
  whale     : ex_netflow, ex_reserve (Coin Metrics exchange flows), vol_surge (Coinbase volume), taker_buy (Binance.US)
"""
from __future__ import annotations
import numpy as np
import pandas as pd

MARKET_FEATURES = ["trend200", "mom90", "mom30", "stretch", "mvrv", "fng", "funding", "rates",
                   "ex_netflow", "ex_reserve", "vol_surge", "taker_buy"]
GROUPS = {"price": ["trend200", "mom90", "mom30", "stretch"], "onchain": ["mvrv"],
          "sentiment": ["fng"], "derivs": ["funding"], "macro": ["rates"],
          "whale": ["ex_netflow", "ex_reserve", "vol_surge", "taker_buy"]}
ALT_FEATURES = ["trend200", "mom90", "rs_btc"]


def _trend(c):
    sma = c.rolling(200, min_periods=200).mean()
    return np.tanh(np.log(c / sma) / 0.25)


def _mom(c, n, scale):
    return np.tanh(np.log(c / c.shift(n)) / scale)


def compute_features(panel: dict) -> dict:
    close, ext = panel["close"], panel["ext"]
    btc = close["BTC"]
    sma200 = btc.rolling(200, min_periods=200).mean()
    mkt = pd.DataFrame(index=close.index)
    mkt["trend200"] = _trend(btc)                                   # H: price above 200d avg -> uptrend
    mkt["mom90"] = _mom(btc, 90, 0.5)                               # H: 3-month momentum persists
    mkt["mom30"] = _mom(btc, 30, 0.3)                               # H: 1-month momentum persists
    mkt["stretch"] = -np.tanh((np.log(btc / sma200) - 0.4) / 0.3)   # H: far above 200d avg = overheated (contrarian)
    lm = np.log(ext["mvrv"])
    z = (lm - lm.rolling(1460, min_periods=365).mean()) / lm.rolling(1460, min_periods=365).std()
    mkt["mvrv"] = -np.tanh(z / 1.5)                                 # H: high MVRV vs 4y norm = top risk (contrarian)
    mkt["fng"] = -(ext["fng"] - 50.0) / 50.0                        # H: extreme greed bearish, fear bullish (contrarian)
    f7 = ext["funding_btc"].rolling(7, min_periods=5).mean() * 365
    mkt["funding"] = -np.tanh(f7 / 0.25)                            # H: crowded longs (high funding) bearish
    mkt["rates"] = -np.tanh((ext["dgs10"] - ext["dgs10"].shift(90)) / 0.75)  # H: rising 10y yields bearish
    # --- whale / smart-money flow proxies ---
    net = (ext["ex_in"] - ext["ex_out"]).rolling(14, min_periods=10).sum() / ext["ex_sply"]
    zn = (net - net.rolling(365, min_periods=180).mean()) / net.rolling(365, min_periods=180).std()
    mkt["ex_netflow"] = -np.tanh(zn / 2)                            # H: coins moving ONTO exchanges = sell pressure
    mkt["ex_reserve"] = -np.tanh((ext["ex_sply"] / ext["ex_sply"].shift(90) - 1) / 0.05)  # H: shrinking exchange reserves = accumulation
    v = ext["volume_btc"]
    vr = np.log(v.rolling(7, min_periods=5).mean() / v.rolling(90, min_periods=60).mean())
    r7 = np.log(btc / btc.shift(7))
    mkt["vol_surge"] = np.tanh(np.clip(vr, 0, None) / 0.5) * np.sign(r7)  # H: volume surge with price up = big buyers stepping in (down = big selling)
    tr = ext["taker_ratio"].rolling(14, min_periods=10).mean()
    mkt["taker_buy"] = np.tanh((tr - 0.5) / 0.03)                   # H: aggressive buyers dominate = demand
    alt = {}
    alt["trend200"] = close.apply(_trend)
    alt["mom90"] = close.apply(lambda c: _mom(c, 90, 0.5))
    ratio = close.div(btc, axis=0)
    alt["rs_btc"] = np.tanh(np.log(ratio / ratio.rolling(90, min_periods=90).mean()) / 0.25)  # H: outperforming BTC persists
    return {"mkt": mkt, "alt": alt, "sma200_btc": sma200}
