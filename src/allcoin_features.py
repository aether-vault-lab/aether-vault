"""Aether Vault all-coin indicator library (author: AV Portfolio Strategist / Grok Bot, 2026-11-28).

ONE set of formulas used by both the live hourly store (src/hourly_store.py) and the step-3 backtest
(src/allcoin_v1.py), so the live numbers and the tested numbers mean the same thing.

Point-in-time rule: a row "as of" time a, falling in UTC day T, may use
  * completed daily bars for days <= T-1 (all rolling stats are shifted by one day), and
  * the latest traded price p (hourly mode: close of the last COMPLETED hourly candle;
    daily mode: the close of day T, i.e. a = end of day T) and the trailing-24h dollar volume.
Nothing uses a bar that had not closed at time a. See research/INDICATORS_ALLCOIN.md for definitions.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

STABLE_OR_PEGGED = {"USDC", "USDT", "DAI", "PYUSD", "EURC", "GUSD", "PAX", "USDP", "USDS", "TUSD", "BUSD", "UST",
                    "USD1", "RLUSD", "FDUSD", "GHO", "USDE", "PAXG", "XAUT", "GYEN", "MUSD", "CBBTC", "WBTC",
                    "CBETH", "LSETH", "WAXL", "USDG", "EUROC", "RAI", "LUSD", "FRAX", "SUSD", "GBPT"}

FEATURES = ["px_ma20", "px_ma50", "px_ma200", "ma50_slope10", "ma200_slope20", "roc7", "roc30", "roc90", "rsi14d",
            "rs_btc_7", "rs_btc_30", "rs_btc_90", "rs_univ_30_pct", "rs_univ_90_pct", "vol_z", "dv30_med",
            "atr14_pct", "rv30", "dd_ath", "brk90", "ext100", "age_days"]


def daily_stats(D: pd.DataFrame, ath_prior: float = np.nan, first_date=None) -> pd.DataFrame:
    """D: completed UTC-day bars indexed by date (open, high, low, close, volume in base units).
    Returns, for each day T, statistics that use ONLY days <= T-1 (shifted), plus close lags."""
    D = D.sort_index()
    c, h, l = D["close"], D["high"], D["low"]
    dv = c * D["volume"]
    S = pd.DataFrame(index=D.index)
    for n in (20, 50, 100, 200):
        S[f"ma{n}"] = c.rolling(n, min_periods=n).mean().shift(1)
    S["ma50_l10"] = S["ma50"].shift(10)
    S["ma200_l20"] = S["ma200"].shift(20)
    for n in (1, 7, 30, 90):
        S[f"c_l{n}"] = c.shift(n)            # close of day T-n
    S["ath_prev"] = np.fmax(h.cummax().shift(1), ath_prior)
    S["hi90_prev"] = h.rolling(90, min_periods=30).max().shift(1)
    ch = c.diff()
    ag = ch.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    al = (-ch).clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    S["ag_prev"], S["al_prev"] = ag.shift(1), al.shift(1)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    S["atr14_prev"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean().shift(1)
    r = np.log(c).diff()
    S["rv30"] = r.rolling(30, min_periods=20).std().shift(1) * np.sqrt(365)
    ldv = np.log(dv.replace(0, np.nan))
    S["dv30_med"] = dv.rolling(30, min_periods=20).median().shift(1)
    S["ldv_mu"] = ldv.rolling(30, min_periods=20).mean().shift(1)
    S["ldv_sd"] = ldv.rolling(30, min_periods=20).std().shift(1)
    # age_days fix (2026-11-29): the live store loads only ~300 daily bars, so D.index.min() capped listing age. Callers pass
    # the first Coinbase candle date from full history; the earlier of the two is used (a listing date is known in advance,
    # so this adds no lookahead).
    fd = D.index.min()
    if first_date is not None and pd.notna(pd.Timestamp(first_date)):
        fd = min(fd, pd.Timestamp(first_date))
    S["first_date"] = fd
    return S


def point_features(S_rows: pd.DataFrame, p: pd.Series, dv24: pd.Series, asof_day: pd.Series) -> pd.DataFrame:
    """S_rows: daily_stats rows aligned to each evaluation row's UTC day T; p: price; dv24: trailing 24h $ volume."""
    S = S_rows
    F = pd.DataFrame(index=p.index)
    for n in (20, 50, 200):
        F[f"px_ma{n}"] = p / S[f"ma{n}"].values - 1
    F["ma50_slope10"] = S["ma50"].values / S["ma50_l10"].values - 1
    F["ma200_slope20"] = S["ma200"].values / S["ma200_l20"].values - 1
    for n in (7, 30, 90):
        F[f"roc{n}"] = p / S[f"c_l{n}"].values - 1
    ch = p - S["c_l1"].values
    ag = (S["ag_prev"].values * 13 + np.clip(ch, 0, None)) / 14
    al = (S["al_prev"].values * 13 + np.clip(-ch, 0, None)) / 14
    F["rsi14d"] = 100 - 100 / (1 + ag / np.where(al == 0, np.nan, al))
    F.loc[(al == 0) & (ag > 0), "rsi14d"] = 100.0
    F["vol_z"] = (np.log(dv24.replace(0, np.nan)) - S["ldv_mu"].values) / S["ldv_sd"].values
    F["dv30_med"] = S["dv30_med"].values
    F["atr14_pct"] = S["atr14_prev"].values / p
    F["rv30"] = S["rv30"].values
    F["dd_ath"] = p / np.fmax(S["ath_prev"].values, p) - 1
    F["brk90"] = p / S["hi90_prev"].values - 1
    F["ext100"] = p / S["ma100"].values
    F["age_days"] = (pd.to_datetime(asof_day.values) - pd.to_datetime(S["first_date"].values)).days
    return F


def add_relative(F: pd.DataFrame, by: str, ref_col: str | None = None) -> pd.DataFrame:
    """F has columns [by, 'asset', roc7/30/90]. Adds rs vs BTC (log-return difference) and universe percentile ranks.
    ref_col (UNIVERSE_v2, 2026-11-29): optional boolean column marking the REFERENCE set for the percentile ranks. When given,
    each row's rs_univ_N_pct = share of reference rows at the same `by` with roc_N <= its own (ties averaged), so adding
    hundreds of illiquid coins to the scored set does not change what "strong vs the (liquid) universe" means. With
    ref_col=None the behaviour is exactly the original (rank within all rows), which the pre-registered allcoin_v1 uses."""
    F = F.copy()
    btc = F[F.asset == "BTC"].set_index(by)
    for n in (7, 30, 90):
        b = F[by].map(np.log1p(btc[f"roc{n}"]))
        F[f"rs_btc_{n}"] = np.log1p(F[f"roc{n}"]) - b
    for n in (30, 90):
        if ref_col is None:
            F[f"rs_univ_{n}_pct"] = F.groupby(by)[f"roc{n}"].rank(pct=True)
            continue
        out = pd.Series(np.nan, index=F.index)
        for _, g in F.groupby(by):
            ref = np.sort(g.loc[g[ref_col].astype(bool), f"roc{n}"].dropna().values)
            if len(ref) == 0: continue
            v = g[f"roc{n}"].values
            lo, hi = np.searchsorted(ref, v, "left"), np.searchsorted(ref, v, "right")
            # a reference row ranks among the reference (average rank / n); a non-reference row is placed as if inserted
            isref = g[ref_col].astype(bool).values
            pct = np.where(isref, (lo + hi + 1) / 2 / len(ref), (lo + hi) / 2 / len(ref))
            pct = np.where(np.isnan(v), np.nan, np.clip(pct, 0, 1))
            out.loc[g.index] = pct
        F[f"rs_univ_{n}_pct"] = out
    return F


def daily_mode_features(D: pd.DataFrame, ath_prior=np.nan) -> pd.DataFrame:
    """Backtest mode: evaluation at the end of each completed day T with p = close[T]."""
    S = daily_stats(D, ath_prior)
    p = D["close"]; dv24 = D["close"] * D["volume"]
    F = point_features(S, p, dv24, pd.Series(D.index, index=D.index))
    F["close"] = p
    return F
