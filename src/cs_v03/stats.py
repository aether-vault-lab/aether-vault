"""Formula-only DSR bar and the bootstrap/Holm helpers (plan sections 6, 7, 9.2). Same formulas as audits/v6_gates.py."""
from __future__ import annotations
import math
from statistics import NormalDist
import numpy as np
from . import constants as K

_N = NormalDist()
GAMMA = 0.5772156649015329
Z95 = 1.6448536269514722


def sr0_daily(N: int, sd_yr: float = K.SD_FLOOR_YR) -> float:
    if N <= 1:
        return 0.0
    s = sd_yr / math.sqrt(365)
    return s * ((1 - GAMMA) * _N.inv_cdf(1 - 1 / N) + GAMMA * _N.inv_cdf(1 - 1 / (N * math.e)))


def bar_daily(N: int, T: int) -> float:
    """Required daily SR: root of (SR - SR0) sqrt(T-1) / sqrt(1 + SR^2/2) = z95 (T = number of returns)."""
    s0 = sr0_daily(N); lo, hi = 0.0, 1.0
    for _ in range(200):
        m = (lo + hi) / 2
        if (m - s0) * math.sqrt(T - 1) / math.sqrt(1 + m * m / 2) > Z95:
            hi = m
        else:
            lo = m
    return hi


def bar_yr(N: int, T: int) -> float:
    return bar_daily(N, T) * math.sqrt(365)


def sharpe_daily(a) -> float:
    a = np.asarray(a, float); sd = a.std(ddof=1) if len(a) > 1 else 0.0
    return float(a.mean() / sd) if sd > 0 else 0.0


def stationary_indices(n: int, block: float, rng: np.random.Generator, draws: int) -> np.ndarray:
    """Politis-Romano stationary bootstrap indices, shape (draws, n)."""
    p = 1.0 / block
    start = rng.integers(0, n, size=(draws, n))
    new = rng.random((draws, n)) < p
    new[:, 0] = True
    pos = np.arange(n)[None, :].repeat(draws, 0)
    last = np.where(new, pos, 0)
    last = np.maximum.accumulate(last, axis=1)
    s0 = np.take_along_axis(start, last, axis=1)
    return (s0 + (pos - last)) % n


def boot_means(x, draws=K.BOOT_DRAWS, block=K.BOOT_BLOCK, seed=K.BOOT_SEED, idx=None) -> np.ndarray:
    x = np.asarray(x, float)
    if idx is None:
        idx = stationary_indices(len(x), block, np.random.default_rng(seed), draws)
    return x[idx].mean(axis=1)


def one_sided_p(x, **kw) -> float:
    """H0 mean <= 0: share of centred bootstrap means >= observed mean."""
    x = np.asarray(x, float); m = x.mean(); bm = boot_means(x, **kw)
    return float((1 + np.sum(bm - m >= m)) / (len(bm) + 1))


def lower95(x, **kw) -> float:
    return float(np.quantile(boot_means(x, **kw), 0.05))


def upper95(x, **kw) -> float:
    return float(np.quantile(boot_means(x, **kw), 0.95))


def sharpe_interval90(x, draws=K.BOOT_DRAWS, block=K.BOOT_BLOCK, seed=K.BOOT_SEED):
    x = np.asarray(x, float)
    idx = stationary_indices(len(x), block, np.random.default_rng(seed), draws)
    s = x[idx]; sd = s.std(axis=1, ddof=1); sr = np.where(sd > 0, s.mean(axis=1) / np.where(sd > 0, sd, 1), 0.0) * math.sqrt(365)
    return float(np.quantile(sr, 0.05)), float(np.quantile(sr, 0.95))


def holm(pvals: dict, alpha=K.HOLM_ALPHA) -> dict:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0])); m = len(items); out = {}; ok = True
    for i, (k, p) in enumerate(items):
        thr = alpha / (m - i); ok = ok and p < thr; out[k] = dict(p=p, threshold=thr, reject=ok)
    return out


def maxdd(v) -> float:
    v = np.asarray(v, float); pk = np.maximum.accumulate(v); return float((1 - v / pk).max()) if len(v) else 0.0
