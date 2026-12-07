"""Statistics of the stitched OOS active series (plan 9). The bootstrap is exactly
wm_v15.stats.one_sided_p(a_t, draws=10000, block=30, seed=20261206); the bar comes from guards.dsr with N from the
ledger (never a literal)."""
from __future__ import annotations
import math

import numpy as np

from . import config as K


def active(r_model, r_bh) -> np.ndarray:
    return np.asarray(r_model, float) - np.asarray(r_bh, float)


def active_sharpe_yr(a) -> float:
    a = np.asarray(a, float)
    return float(a.mean() / a.std(ddof=1) * math.sqrt(365))


def boot_p(a, _fn=None) -> float:
    if _fn is None:
        from wm_v15.stats import one_sided_p as _fn
    return float(_fn(np.asarray(a, float), draws=K.BOOT["draws"], block=K.BOOT["block"], seed=K.BOOT["seed"]))


def bar(N: int, T: int, sd_yr: float) -> float:
    from guards.dsr import bar_yr
    return float(bar_yr(int(N), int(T), sd_yr=max(K.SD_FLOOR, float(sd_yr))))


def sd_trials(sharpes) -> float:
    s = np.asarray(sharpes, float)
    return max(K.SD_FLOOR, float(s.std(ddof=1))) if len(s) > 1 else K.SD_FLOOR


def dsr(a, N: int, sd_yr: float) -> float:
    """DSR with the actual skew and kurtosis of a_t and sr0 from guards.dsr at (N, sd_yr)."""
    from statistics import NormalDist
    from guards.dsr import sr0_daily
    a = np.asarray(a, float)
    sr = a.mean() / a.std(ddof=1)
    g = float(((a - a.mean()) ** 3).mean() / a.std(ddof=0) ** 3)
    k = float(((a - a.mean()) ** 4).mean() / a.std(ddof=0) ** 4)
    s0 = sr0_daily(int(N), sd_yr=max(K.SD_FLOOR, sd_yr))
    den = math.sqrt(max(1 - g * sr + (k - 1) / 4 * sr * sr, 1e-12))
    return float(NormalDist().cdf((sr - s0) * math.sqrt(len(a) - 1) / den))


def flip_rates(choices) -> dict:
    dims = {"top": [], "bot": [], "h": [], "b2": []}
    for c, _t in choices:
        ts, kt = c.top.rsplit("_k", 1); bs, kb = c.bot.rsplit("_k", 1)
        dims["top"].append((ts, kt)); dims["bot"].append((bs, kb)); dims["h"].append(c.h); dims["b2"].append(c.b2)
    out = {}
    for d, v in dims.items():
        if len(v) > 1:
            out[d] = sum(a != b for a, b in zip(v, v[1:])) / (len(v) - 1)
    return out
