"""Statistics for the official tests: active returns, the audits/v6_gates.py / run_v63 DSR formula with N passed explicitly
(never a module-level hard-coded N; the v6.3 N defect is not repeated), the required-Sharpe bar solver used by
research/scripts/wm_v14_recount.py, a date-block stationary bootstrap (mean block 30), and Holm."""
from __future__ import annotations
import math
from statistics import NormalDist
import numpy as np
import pandas as pd

from . import constants as K

_N = NormalDist()


def skew(a):
    a = np.asarray(a, float); return float(((a - a.mean()) ** 3).mean() / a.std() ** 3)


def kurt(a):
    a = np.asarray(a, float); return float(((a - a.mean()) ** 4).mean() / a.std() ** 4)


def active(nav: pd.Series, bh: pd.Series) -> pd.Series:
    j = nav.index.intersection(bh.index)
    return (nav[j].pct_change() - bh[j].pct_change()).dropna()


def sharpe_daily(a) -> float:
    a = np.asarray(a, float)
    sd = a.std(ddof=1)
    return float(a.mean() / sd) if sd > 0 else 0.0


def sr0_daily(N: int, var_trials_daily: float) -> float:
    var = max(var_trials_daily, (K.SR_SD_FLOOR_YR / math.sqrt(365)) ** 2)
    g = K.EULER_GAMMA
    return math.sqrt(var) * ((1 - g) * _N.inv_cdf(1 - 1 / N) + g * _N.inv_cdf(1 - 1 / (N * math.e)))


def dsr(a, N: int, trial_srs_daily) -> dict:
    """Bailey & Lopez de Prado DSR exactly as src/run_v63.dsr / audits/v6_gates.py, but with N an explicit argument."""
    a = np.asarray(a, float)
    if not (isinstance(N, int) and N >= 2):
        raise ValueError("N must be an explicit integer >= 2")
    sr = sharpe_daily(a)
    vt = float(np.var(np.asarray(trial_srs_daily, float), ddof=1)) if len(trial_srs_daily) > 1 else 0.0
    s0 = sr0_daily(N, vt)
    T = len(a); g, k = skew(a), kurt(a)
    den = math.sqrt(max(1 - g * sr + (k - 1) / 4 * sr * sr, 1e-12))
    return dict(N=N, T=T, active_sr_yr=sr * math.sqrt(365), sr0_yr=s0 * math.sqrt(365), trial_sd_yr=math.sqrt(vt * 365),
                sd_used_yr=max(math.sqrt(vt * 365), K.SR_SD_FLOOR_YR), skew=g, kurtosis=k,
                DSR=float(_N.cdf((sr - s0) * math.sqrt(T - 1) / den)))


def bar(N: int, T: int, sd_yr: float = K.SR_SD_FLOOR_YR) -> float:
    """Required annual active Sharpe for DSR >= 0.95 under normal returns (wm_v14_recount.py convention)."""
    s0 = sd_yr * ((1 - K.EULER_GAMMA) * _N.inv_cdf(1 - 1 / N) + K.EULER_GAMMA * _N.inv_cdf(1 - 1 / (N * math.e))) / math.sqrt(365)
    lo, hi = 0.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2; d = mid / math.sqrt(365)
        if _N.cdf((d - s0) * math.sqrt(T - 1) / math.sqrt(1 + 0.5 * d * d)) >= K.DSR_BAR:
            hi = mid
        else:
            lo = mid
    return hi


def stationary_indices(n: int, block: float, rng: np.random.Generator, draws: int = 1) -> np.ndarray:
    """Politis-Romano stationary bootstrap index paths (draws x n): geometric block lengths with mean = block,
    uniform block starts, circular wrap."""
    starts = rng.integers(0, n, size=(draws, n))
    newb = rng.random((draws, n)) < (1.0 / block)
    newb[:, 0] = True
    t = np.arange(n)[None, :]
    last = np.maximum.accumulate(np.where(newb, t, 0), axis=1)
    s0 = np.take_along_axis(starts, last, axis=1)
    return (s0 + (t - last)) % n


def boot_means(x, draws=K.BOOT_DRAWS, block=K.BOOT_BLOCK, seed=K.BOOT_SEED) -> np.ndarray:
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    out = []
    left = draws
    while left > 0:
        k = min(1000, left)
        out.append(x[stationary_indices(len(x), block, rng, k)].mean(axis=1))
        left -= k
    return np.concatenate(out)


def one_sided_p(x, **kw) -> float:
    """H0: mean <= 0. Centered stationary bootstrap: p = (1 + #{m*_b - m >= m}) / (B + 1)."""
    x = np.asarray(x, float); m = x.mean(); bm = boot_means(x, **kw)
    return float((1 + np.sum(bm - m >= m)) / (len(bm) + 1))


def upper95(x, **kw) -> float:
    """One-sided 95% upper bound of the mean daily active return (percentile of the stationary bootstrap)."""
    return float(np.quantile(boot_means(x, **kw), 0.95))


def holm(pvals: dict, alpha=K.HOLM_ALPHA) -> dict:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items); out = {}; stop = False
    for r, (k, pv) in enumerate(items):
        thr = alpha / (m - r)
        rej = (not stop) and pv <= thr
        if not rej:
            stop = True
        out[k] = dict(p=pv, threshold=thr, reject=rej)
    return out


def cagr(nav: pd.Series) -> float:
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1) if yrs > 0 else float("nan")


def maxdd(nav: pd.Series) -> float:
    v = nav.to_numpy(float); pk = np.maximum.accumulate(v)
    return float((1 - v / pk).max())


def J(nav: pd.Series, bh: pd.Series) -> float:
    """Cumulative active log return vs BH-BTC (plan 5.5): ln(NAV_end/NAV_start) - ln(BH_end/BH_start)."""
    return float(math.log(nav.iloc[-1] / nav.iloc[0]) - math.log(bh.iloc[-1] / bh.iloc[0]))
