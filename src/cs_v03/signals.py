"""Point-in-time features and family votes (plan sections 3, 4.1, F, 5.4/5.5). Pure functions on a daily calendar.

Conventions (research/CS_V03_INTERPRETATIONS.md):
- Every input is indexed by its value date; a lag of k days means the value dated t-k is the latest usable at decision t.
- pct(x)_t = mean over valid window values (trailing W_PCT days incl. t) of [value <= x_t]; needs MIN_OBS valid values.
- A vote persists PERSIST days after its condition last held, counted only from the segment's first day (W-2).
- Weekly W-SUN crosses: the cross event is dated on the Sunday; "within 30 days" is the vote's persistence window.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from . import constants as K


def calendar(start, end) -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq="D")


def on(cal, s: pd.Series) -> np.ndarray:
    return s.reindex(cal).to_numpy(float) if s is not None else np.full(len(cal), np.nan)


def lag(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 0:
        return x.copy()
    out = np.full_like(x, np.nan, dtype=float); out[k:] = x[:-k]; return out


def pct(x: np.ndarray, w: int, min_obs: int) -> np.ndarray:
    x = np.asarray(x, float); n = len(x)
    pad = np.concatenate([np.full(w - 1, np.nan), x])
    win = sliding_window_view(pad, w)                       # (n, w), last column = today
    valid = ~np.isnan(win)
    cnt = valid.sum(1)
    le = (win <= x[:, None]) & valid
    out = le.sum(1) / np.where(cnt > 0, cnt, 1)
    out[(cnt < min_obs) | np.isnan(x)] = np.nan
    return out


def pct_regime(x: np.ndarray, cal, splits, w, min_obs) -> np.ndarray:
    """Rank only against values of the same classifier regime (plan 5.5)."""
    edges = [pd.Timestamp(s) for s in sorted(splits or [])]
    reg = np.searchsorted(np.array(edges, dtype="datetime64[ns]"), cal.values, side="right")
    out = np.full(len(x), np.nan)
    for r in np.unique(reg):
        m = reg == r
        xr = np.where(m, x, np.nan)
        out[m] = pct(xr, w, min_obs)[m]
    return out


def roll_mean_full(x: np.ndarray, k: int, cal=None, splits=None) -> np.ndarray:
    """k-day mean requiring all k values valid (and, with splits, all k in one regime)."""
    x = np.asarray(x, float)
    if len(x) < k:
        return np.full(len(x), np.nan)
    win = sliding_window_view(np.concatenate([np.full(k - 1, np.nan), x]), k)
    out = win.mean(1)
    out[np.isnan(win).any(1)] = np.nan
    if splits:
        edges = np.array([pd.Timestamp(s) for s in sorted(splits)], dtype="datetime64[ns]")
        reg = np.searchsorted(edges, cal.values, side="right")
        rw = sliding_window_view(np.concatenate([np.full(k - 1, -1), reg]), k)
        out[(rw != rw[:, -1:]).any(1)] = np.nan
    return out


def persist(cond: np.ndarray, days: int, first: int = 0) -> np.ndarray:
    """vote_t = cond held on some s in (t - days, t] with s >= first (segment start index; W-2)."""
    c = np.nan_to_num(np.asarray(cond, float), nan=0.0) > 0
    c[:first] = False
    idx = np.where(c, np.arange(len(c)), -10 ** 9)
    last = np.maximum.accumulate(idx)
    out = (np.arange(len(c)) - last) < days
    out[:first] = False
    return out


def weekly_cross(close: np.ndarray, cal, weeks: int):
    """(cross_above, cross_below) event arrays dated on completed W-SUN weeks; needs `weeks` weekly closes."""
    s = pd.Series(close, index=cal).ffill()
    wk = s.resample("W-SUN").last()
    wk = wk[wk.index <= cal[-1]]
    sma = wk.rolling(weeks, min_periods=weeks).mean()
    above = (wk > sma) & (wk.shift(1) <= sma.shift(1))
    below = (wk < sma) & (wk.shift(1) >= sma.shift(1))
    up = above.reindex(cal, fill_value=False).to_numpy(bool)
    dn = below.reindex(cal, fill_value=False).to_numpy(bool)
    return up, dn


def ath_within(close: np.ndarray, days: int) -> np.ndarray:
    c = pd.Series(close).ffill().to_numpy(float)
    run = np.fmax.accumulate(np.nan_to_num(c, nan=-np.inf))
    setday = np.where(np.isfinite(c) & (c >= run), np.arange(len(c)), -10 ** 9)
    last = np.maximum.accumulate(setday)
    return (np.arange(len(c)) - last) < days


def btc_votes(mk: dict, cal, p: dict, first: int, drop=()) -> dict:
    """Daily BTC family votes and k counts on calendar `cal` (decision after the close of each day)."""
    L = p["LAG_EXTRA"]
    close = on(cal, mk["btc"]["close"].where(mk["btc"]["volume"] > 0))
    mv = lag(on(cal, mk["mvrv"]), K.LAGS["cm"] + L)
    pmv = pct(mv, p["W_PCT"], p["MIN_OBS"])
    f1 = on(cal, mk["funding"])
    f7 = lag(roll_mean_full(f1, 7), K.LAGS["funding"] + L)
    pf = pct(f7, p["W_PCT"], p["MIN_OBS"])
    splits = p["WIKI_SPLITS"] if p.get("WIKI_SPLITS") is not None else K.WIKI_REGIME_SPLITS
    wv = on(cal, mk["wiki"])
    w7 = roll_mean_full(wv, 7, cal, splits)
    pw = lag(pct_regime(w7, cal, splits, p["W_PCT"], p["MIN_OBS"]), K.LAGS["wiki"] + L)
    up, dn = weekly_cross(close, cal, p["SMA_W"])
    ath = ath_within(close, p["ATH_DAYS"])
    P = p["PERSIST"]
    v = {
        "T-VAL": persist(pmv >= p["Q_TOP"], P, first),
        "T-LEV": persist(pf >= p["Q_TOP"], P, first),
        "T-ATT": persist(pw >= p["Q_TOP"], P, first),
        "T-TREND": persist(dn, P, first) & ath,
        "B-VAL": persist(pmv <= p["Q_BOT"], P, first),
        "B-LEV": persist(f7 < 0, P, first),
        "B-TREND": persist(up, P, first),
    }
    for d in drop:
        v[d] = np.zeros(len(cal), bool)
    k_top = v["T-VAL"].astype(int) + v["T-LEV"] + v["T-ATT"] + v["T-TREND"]
    k_bot = v["B-VAL"].astype(int) + v["B-LEV"] + v["B-TREND"]
    return dict(votes=v, k_top=k_top, k_bot=k_bot, close=close, up_event=up, pmv=pmv, f7=f7)


def btc_episodes(k_top, k_bot, first: int = 0):
    """Top/bottom episode state per day from the segment's first day (plan 3.2). 1 = top, -1 = bottom, 0 = none."""
    st = np.zeros(len(k_top), int); cur = 0
    for i in range(first, len(k_top)):
        if cur == 1 and k_top[i] == 0:
            cur = 0
        if cur == -1 and k_bot[i] == 0:
            cur = 0
        if k_top[i] >= 2:
            cur = 1
        elif cur == 0 and k_bot[i] >= 2 and k_top[i] <= 1:
            cur = -1
        st[i] = cur
    return st


def ramp(k, n: int, denom=None):
    """The one ramp r(k, n) = (k-1)+/(n-1); price-only coins use (k-1)+/PRICE_ONLY_STEP_DENOM capped at 1 (plan 4.5)."""
    k = np.asarray(k, float)
    d = (n - 1) if denom is None else denom
    return np.clip((k - 1) / d, 0.0, 1.0)


# ---------------------------------------------------------------- coins and family F
def coin_real_close(df: pd.DataFrame, cal) -> np.ndarray:
    return on(cal, df["close"].where((df["volume"] > 0) & (df["close"] > 0)))


def coin_real_open(df: pd.DataFrame, cal) -> np.ndarray:
    return on(cal, df["open"].where((df["volume"] > 0) & (df["open"] > 0)))


def eligible_mask(cc: np.ndarray, days: int) -> np.ndarray:
    return np.cumsum(~np.isnan(cc)) >= days


def f1_scores(closes: dict, elig: dict, p: dict) -> dict:
    """F1: cross-sectional percentile (i-1)/(m-1) of the 90-day log return among eligible coins (peer-only; C-2)."""
    if p["F1_LEGS"] != "peer_only":
        raise ValueError("F1_LEGS must be 'peer_only' (C-2)")
    syms = sorted(closes)
    if not syms:
        return {}
    w = p["F_WIN"]
    R = np.vstack([np.log(closes[s] / lag(closes[s], w)) for s in syms])
    E = np.vstack([elig[s] for s in syms])
    R[~E] = np.nan
    return {s: v for s, v in zip(syms, _xs_rank(R, p["F_MIN"]))}


def _xs_rank(R: np.ndarray, min_n: int) -> np.ndarray:
    out = np.full_like(R, np.nan)
    for t in range(R.shape[1]):
        col = R[:, t]; ok = ~np.isnan(col); m = int(ok.sum())
        if m < max(min_n, 2):
            continue
        r = pd.Series(col[ok]).rank(method="average").to_numpy()
        out[ok, t] = (r - 1) / (m - 1)
    return out


def f2_scores(llama: dict, elig: dict, cal, p: dict) -> dict:
    """F2: mean of cross-sectional ranks of ln(x7(t)/x7(t-90)) for fees and DEX volume, DefiLlama lag +2 d, among
    usage-covered eligible usage-list coins; abstains (NaN) before coverage + 97 d, with < 3 coins, or a missing/zero window."""
    syms = [s for s in K.USAGE_LIST if s in llama and s in elig]
    if not syms:
        return {}
    w = p["F_WIN"]; L = K.LAGS["llama"] + p["LAG_EXTRA"]
    G = {}
    for kind in ("fees", "dex"):
        rows = []
        for s in syms:
            x = on(cal, llama[s].get(kind))
            x = np.where(x > 0, x, np.nan)
            x7 = roll_mean_full(x, 7)
            g = np.log(x7 / lag(x7, w))
            first = np.argmax(~np.isnan(x)) if (~np.isnan(x)).any() else len(x)
            g[: min(len(g), first + w + p["F_COVER_EXTRA"])] = np.nan
            g = lag(g, L)
            g[~elig[s]] = np.nan
            rows.append(g)
        G[kind] = _xs_rank(np.vstack(rows), p["F_MIN"])
    F2 = (G["fees"] + G["dex"]) / 2.0
    return {s: F2[i] for i, s in enumerate(syms)}


def coin_votes(sym, cc, btc_close, cal, p, first, btc_state, F1=None, F2=None, drop=()) -> dict:
    """Coin family votes (plan 4.1). n = 4 for the usage list on every date (abstaining F = not agreeing), else 3."""
    P = p["PERSIST"]
    s = pd.Series(cc)
    sma = s.rolling(p["CVAL_SMA"], min_periods=p["CVAL_SMA"]).mean().shift(1).to_numpy()
    cval = pct(cc / sma, p["W_PCT"], p["MIN_OBS"]) <= p["Q_BOT"]
    ratio = cc / btc_close
    rs_up, rs_dn = weekly_cross(ratio, cal, p["RS_W"])
    up, dn = weekly_cross(cc, cal, 20)
    ath = ath_within(cc, p["ATH_DAYS"])
    usage = sym in K.USAGE_LIST
    v = {
        "G-BTC": persist(btc_state == -1, P, first),
        "C-VAL": persist(cval, P, first),
        "C-RS-UP": persist(rs_up, P, first),
        "G-BTC-TOP": persist(btc_state == 1, P, first),
        "C-TREND": persist(dn, P, first) & ath,
        "C-RS-DN": persist(rs_dn, P, first),
    }
    if usage:
        f1 = F1 if F1 is not None else np.full(len(cal), np.nan)
        f2 = F2 if F2 is not None else np.full(len(cal), np.nan)
        v["F-UP"] = persist((f1 >= 1 - p["F_CUT"]) & (f2 >= 1 - p["F_CUT"]), P, first)
        v["F-DN"] = persist((f1 <= p["F_CUT"]) & (f2 <= p["F_CUT"]), P, first)
    for d in drop:
        if d in v:
            v[d] = np.zeros(len(cal), bool)
    kb = v["G-BTC"].astype(int) + v["C-VAL"] + v["C-RS-UP"] + (v["F-UP"] if usage else 0)
    ks = v["G-BTC-TOP"].astype(int) + v["C-TREND"] + v["C-RS-DN"] + (v["F-DN"] if usage else 0)
    n = 4 if usage else 3
    denom = None if usage else p["PRICE_ONLY_STEP_DENOM"]
    return dict(votes=v, k_buy=kb, k_sell=ks, n=n, denom=denom)
