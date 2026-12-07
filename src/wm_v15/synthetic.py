"""Synthetic inputs for tests and the dry run. No market data: every price is drawn from a seeded generator.
make_universe(): a toy universe with staggered listings, 1-2 day holes, 3-day gaps (delists), zero-volume halt rows and
a holdout role. real_structure(): keeps the real files' calendar structure (listing dates, which days are real, volume
presence) but replaces every price and volume with synthetic draws, so the plumbing meets real edge cases without
producing any real-data performance number."""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import constants as K


def _path(rng, n, mu, sig, p0):
    r = rng.normal(mu, sig, n)
    # regime swings so zones and confirmations fire
    r += 0.004 * np.sin(np.arange(n) / rng.uniform(60, 200) + rng.uniform(0, 6))
    c = p0 * np.exp(np.cumsum(r))
    o = c * np.exp(rng.normal(0, sig / 3, n))
    hi = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, sig / 2, n)))
    lo = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, sig / 2, n)))
    v = np.exp(rng.normal(15, 1.0, n))
    return o, hi, lo, c, v


def frame(dates, o, h, l, c, v):
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=v), index=pd.DatetimeIndex(dates, name="date"))


def make_universe(n_disc=24, n_hold=6, seed=7, start=K.DATA_START, end=K.DATA_END):
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, end, freq="D")
    raw, roles, meta = {}, {}, {}
    o, h, l, c, v = _path(rng, len(dates), 0.0012, 0.035, 300.0)
    raw["BTC"] = (frame(dates, o, h, l, c, v), frame(dates[:0], *[[]] * 5))
    roles["BTC"] = "BTC"; meta["BTC"] = dict(listing=str(dates[0].date()), year=2015, stratum="BTC")
    names = [f"S{k:02d}" for k in range(n_disc)] + [f"H{k:02d}" for k in range(n_hold)]
    for k, a in enumerate(names):
        lst = dates[int(rng.integers(0, len(dates) - 900))]
        dd = dates[dates >= lst]
        n = len(dd)
        o, h, l, c, v = _path(rng, n, rng.normal(0.0004, 0.001), rng.uniform(0.04, 0.08), rng.uniform(0.05, 50))
        real = np.ones(n, dtype=bool)
        for _ in range(int(rng.integers(0, 4))):              # 1-2 day holes (tolerated)
            s = int(rng.integers(5, n - 5)); real[s:s + int(rng.integers(1, 3))] = False
        if k % 5 == 3:                                        # a 3-day gap then relist (B17 / RL1)
            s = int(rng.integers(n // 3, 2 * n // 3)); real[s:s + 4] = False
        if k % 7 == 5:                                        # permanent delist
            real[int(rng.integers(n // 2, n - 10)):] = False
        F = frame(dd, o, h, l, c, v)
        Z = F[~real].copy(); Z["volume"] = 0.0
        if len(Z) and k % 4 == 1:                             # an adverse low on a zero-volume row (HL1)
            Z.iloc[0, Z.columns.get_loc("low")] = Z["low"].iloc[0] * 0.5
        raw[a] = (F[real], Z)
        roles[a] = "disc" if a.startswith("S") else "hold"
        meta[a] = dict(listing=str(dd[0].date()), year=int(dd[0].year), stratum="syn")
    return raw, roles, meta


def make_ext(dates, seed=11):
    rng = np.random.default_rng(seed)
    n = len(dates)
    levels = {}
    for s in (1, 2, 42):
        L = np.ones(n); cur = 1.0
        for i in range(n):
            if rng.random() < 0.004:
                cur = float(rng.choice([0.25, 0.5, 0.75, 1.0]))
            L[i] = cur
        L[dates < pd.Timestamp("2019-01-01")] = np.nan
        levels[s] = L
    rf = np.full(n, 0.02 / 365)
    fng = pd.Series(rng.integers(5, 95, n).astype(float), index=dates)
    return levels, rf, fng


def real_structure(raw: dict, seed=19):
    """Keep dates of real candles and zero-volume rows; replace all prices and volumes with synthetic draws."""
    rng = np.random.default_rng(seed)
    out = {}
    for a in raw:
        D, Z = raw[a]
        idx = D.index.union(Z.index) if Z is not None and len(Z) else D.index
        if len(idx) == 0:
            out[a] = (D, Z); continue
        full = pd.date_range(idx.min(), idx.max(), freq="D")
        o, h, l, c, v = _path(rng, len(full), 0.0005, 0.05, rng.uniform(0.1, 100))
        F = frame(full, o, h, l, c, v)
        Dn = F.loc[D.index]
        Zn = F.loc[Z.index].copy() if Z is not None and len(Z) else F.iloc[:0].copy()
        Zn["volume"] = 0.0
        out[a] = (Dn, Zn)
    return out
