"""Buy-zone B, sell-zone S, 2-of-4 buy confirmation, 1-of-2 sell confirmation, stage labels, live blow-off, and the
daily MOM analogue of src/monitor.py (plan sections 2.1-2.3, 5.2). All on each asset's REAL-candle sequence, causal."""
from __future__ import annotations
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as swv

from . import constants as K

EARLY, INZONE, MOVED = 1, 2, 3


def clip01(x):
    return np.clip(x, 0.0, 1.0)


def nanmean_terms(*ts):
    M = np.vstack(ts)
    ok = np.isfinite(M)
    n = ok.sum(axis=0)
    s = np.where(ok, M, 0.0).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, s / np.maximum(n, 1), np.nan)


def window_extreme_pos(x: np.ndarray, w: int, kind: str):
    """For each t: (value, index) of the min ('min') or max ('max') of x over [t-w+1, t]; NaN-free windows only.
    First occurrence wins on ties."""
    n = len(x)
    val = np.full(n, np.nan); idx = np.full(n, -1)
    if n < w:
        return val, idx
    W = swv(x, w)
    bad = ~np.isfinite(W).all(axis=1)
    if kind == "min":
        p = np.argmin(np.where(np.isfinite(W), W, np.inf), axis=1)
    else:
        p = np.argmax(np.where(np.isfinite(W), W, -np.inf), axis=1)
    t = np.arange(w - 1, n)
    v = W[np.arange(len(W)), p]
    v[bad] = np.nan; p = np.where(bad, -1, p + t - (w - 1))
    val[w - 1:] = v; idx[w - 1:] = p
    return val, idx


def stage_codes(inzone: np.ndarray, close: np.ndarray, side: str, moved_extra: np.ndarray, p) -> np.ndarray:
    """Plan 2.3: trigger = first day of the current contiguous spell (on the real-candle sequence); reference extreme =
    min (buy) / max (sell) real close from trigger through t."""
    out = np.zeros(len(close), dtype=np.int8)
    ref = np.nan
    for i in range(len(close)):
        if not inzone[i]:
            ref = np.nan; continue
        ref = close[i] if not np.isfinite(ref) else (min(ref, close[i]) if side == "buy" else max(ref, close[i]))
        d = (close[i] / ref - 1.0) if side == "buy" else (1.0 - close[i] / ref)
        if moved_extra[i] or d > p["Z18"]:
            out[i] = MOVED
        elif d > p["Z17"]:
            out[i] = INZONE
        else:
            out[i] = EARLY
    return out


def mom_raw(f: dict) -> np.ndarray:
    """src/monitor.py TERMS (weights 25/15/10/20/10/10/10), clip() of a non-finite input = 0 (monitor.clip)."""
    def c(x, lo=-1.0, hi=1.0):
        x = np.asarray(x, float)
        return np.where(np.isfinite(x), np.clip(x, lo, hi), 0.0)
    brk = f["brk90"]
    t6 = np.where(np.isfinite(brk), c(1 - 2 * (-(brk) - 0.05) / 0.40), 0.0)
    rsi = f["rsi14d"]
    t7 = -c((f["ext100"] - 1.5) / 1.0, 0, 1) - np.where(np.nan_to_num(rsi, nan=-1) >= 80, 0.5, 0.0)
    return (25 * c(f["px_ma200"] / 0.20) + 15 * c(f["ma200_slope20"] / 0.05) + 10 * c(f["px_ma50"] / 0.15)
            + 20 * c(f["rs_btc_90"] / 0.50) + 10 * c((f["rs_univ_30_pct"] - 0.5) * 2) + 10 * t6 + 10 * t7)


def compute(P, p: dict, variant_200w: bool = False) -> dict:
    """Calendar (nD x nA) signal arrays for one parameter set p (Z4/Z10 from the grid or baseline)."""
    nD, nA = P.C.shape
    G = {k: np.full((nD, nA), np.nan) for k in ("B", "S", "sbuy_strength", "rs_btc_30")}
    I = {k: np.zeros((nD, nA), dtype=np.int8) for k in ("bstage", "sstage", "bcount", "scount", "c1", "c2", "c3", "c4")}
    Bdef_n = np.zeros((nD, nA))
    used200w = np.zeros((nD, nA), dtype=bool)
    F = P.feats
    fng = P.ext["fng_lag1"]
    rsall = F["rs_btc_30"]
    for j, a in enumerate(P.assets):
        S_ = P.series.get(a)
        if S_ is None or len(S_) == 0:
            continue
        pos = P.dates.get_indexer(S_.index)
        g = lambda k: F[k][pos, j]
        close = S_["close"].to_numpy(float); low = S_["low"].to_numpy(float); high = S_["high"].to_numpy(float)
        pma200 = g("px_ma200"); rsi = g("rsi14d"); dd = g("dd_ath"); ext = g("ext100"); roc30 = g("roc30")
        volz = g("vol_z"); pmaT5 = g("px_maT5"); brk = g("brk90"); rs30 = rsall[pos, j]
        Lt = pma200.copy()
        if variant_200w:
            w = g("l200w"); u = np.isfinite(w) & np.isfinite(pma200)
            Lt = np.where(u, w, pma200); used200w[pos, j] = u
        # ---- B (2.1): ineligible (NaN) when px_ma200 undefined
        b1 = clip01(-Lt / p["Z1"]); b2 = clip01((30.0 - rsi) / p["Z2"]); b3 = clip01((-dd - p["Z3"]) / p["Z1"])
        B = nanmean_terms(b1, b2, b3); B = np.where(np.isfinite(pma200), B, np.nan)
        # ---- S (2.2)
        e1 = nanmean_terms(clip01((ext - p["Z5"]) / p["Z6"]), clip01(pma200 / p["Z1"]))
        S = nanmean_terms(e1, clip01((rsi - 70.0) / p["Z2"]), clip01((roc30 - p["Z7"]) / p["Z1"]), clip01((volz - p["Z8"]) / p["Z9"]))
        # ---- buy confirmation (2.2a)
        vz = pd.Series(volz)
        mx = vz.rolling(p["Z11"], min_periods=p["Z11"]).max().shift(1).to_numpy()
        c1 = np.isfinite(mx) & np.isfinite(volz) & (mx >= p["Z8"]) & (volz <= p["Z12"] * mx)
        w = int(p["Z13"])
        rlo, rlo_i = window_extreme_pos(low, w, "min")
        elo = np.full(len(low), np.nan); elo_i = np.full(len(low), -1)
        elo[w:] = rlo[:-w]; elo_i[w:] = rlo_i[:-w]
        okw = np.isfinite(rlo) & np.isfinite(elo)
        rsi_at = lambda idx: np.where(idx >= 0, rsi[np.clip(idx, 0, None)], np.nan)
        hl = okw & (rlo > elo)
        div = okw & (rlo < elo) & (rsi_at(rlo_i) > rsi_at(elo_i))
        c2 = hl | div
        c3 = np.isfinite(pmaT5) & (pmaT5 >= 0)
        rs_lag = np.full(len(rs30), np.nan); k = int(p["Z14"])
        if len(rs30) > k:
            rs_lag[k:] = rs30[:-k]
        c4 = np.isfinite(rs30) & np.isfinite(rs_lag) & (rs30 > rs_lag)
        bcount = c1.astype(int) + c2 + c3 + c4
        # ---- sell confirmation
        rhi, rhi_i = window_extreme_pos(high, w, "max")
        ehi = np.full(len(high), np.nan); ehi_i = np.full(len(high), -1)
        ehi[w:] = rhi[:-w]; ehi_i[w:] = rhi_i[:-w]
        sa = np.isfinite(volz) & (volz >= p["Z8"])
        sb = (np.isfinite(brk) & (brk >= p["Z16"]) & np.isfinite(rhi) & np.isfinite(ehi)
              & (rsi_at(rhi_i) < rsi_at(ehi_i)))
        scount = sa.astype(int) + sb
        # ---- stages (2.3)
        inB = np.isfinite(B) & (B >= p["Z4"]); inS = np.isfinite(S) & (S >= p["Z4"])
        bst = stage_codes(inB, close, "buy", np.isfinite(Lt) & (Lt >= 0), p)
        sst = stage_codes(inS, close, "sell", np.isfinite(ext) & (ext < p["Z5"]), p)
        G["B"][pos, j], G["S"][pos, j] = B, S
        G["rs_btc_30"][pos, j] = rs30
        I["bstage"][pos, j], I["sstage"][pos, j] = bst, sst
        I["bcount"][pos, j], I["scount"][pos, j] = bcount, scount
        I["c1"][pos, j], I["c2"][pos, j], I["c3"][pos, j], I["c4"][pos, j] = c1, c2, c3, c4
        bn = np.zeros(nD); bn[pos] = np.isfinite(B); Bdef_n[:, j] = np.cumsum(bn)
    out = dict(G, **I)
    out["Bdef_n"] = Bdef_n
    out["used200w"] = used200w
    # blow-off (live rule, src/monitor.py; F&G one-day lag)
    ext, rsi = F["ext100"], F["rsi14d"]
    with np.errstate(invalid="ignore"):
        out["blowoff"] = (ext >= p["M6"]) & (rsi >= p["M7"]) & (fng[:, None] >= p["M8"])
        mr = mom_raw(F)
        mr = np.where(P.real, mr, np.nan)
        out["mom_raw"] = mr
        out["mom_s"] = np.maximum(0.0, np.clip(mr, -p["M9"], p["M9"]) / 100.0)
        out["mom_entry"] = P.real & (mr >= p["M1"]) & (ext <= p["M3"]) & (rsi <= p["M4"])
        out["mom_blow"] = out["blowoff"]
        out["mom_trim"] = P.real & (out["blowoff"] | (mr <= p["M2"]) | (ext >= p["M5"]))
        out["mom_blow_conf"] = (((ext >= p["M6"]).astype(int) + (rsi >= p["M7"]) + (fng[:, None] >= p["M8"])) / 3.0)
    out["p"] = dict(p)
    return out
