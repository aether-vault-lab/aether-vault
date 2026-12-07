"""Point-in-time panel construction: per-asset features from the pinned src/allcoin_features.py formulas on REAL candles
only, cross-sectional columns recomputed on the evaluated (discovery) set only, the pinned v5 cycle-only BTC layer, the
T-bill cash rate and Fear & Greed with their plan lags. Everything at row t uses data <= t."""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd

from . import constants as K
from .data import Panel, cohort_of

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from allcoin_features import daily_mode_features          # noqa: E402  (pinned feature code)

FEAT_COLS = ["px_ma20", "px_ma50", "px_ma200", "ma200_slope20", "roc30", "roc90", "rsi14d", "vol_z", "dv30_med", "rv30",
             "dd_ath", "brk90", "ext100"]


def asset_frame(D: pd.DataFrame, T5: int = 20) -> pd.DataFrame:
    """Features on the real-candle series D (index = real dates). allcoin_features rolling windows therefore count REAL
    closes (CL1: 200 real closes before px_ma200 is defined)."""
    F = daily_mode_features(D)[FEAT_COLS + ["close", "roc7"]].copy()
    c = D["close"]
    F["px_maT5"] = c / c.rolling(T5, min_periods=T5).mean().shift(1) - 1
    F["low"], F["high"], F["volume"], F["open"] = D["low"], D["high"], D["volume"], D["open"]
    F["nreal"] = np.arange(1, len(D) + 1, dtype=float)
    return F.replace([np.inf, -np.inf], np.nan)


def weekly_l200(D: pd.DataFrame) -> pd.Series:
    """Report-only 200-week variant (plan section 2.4 / 5.4): L = close / SMA(200 completed weekly closes) - 1, weeks
    ending Sunday strictly before t (completed and not containing day t's close). NaN if fewer than 200 weeks."""
    c = D["close"]
    wk = c.resample("W-SUN").last().dropna()
    sma = wk.rolling(200, min_periods=200).mean()
    # for day t use the latest week-end < t
    s_prev = pd.Series(np.nan, index=c.index)
    we = sma.index
    pos = np.searchsorted(we.values, c.index.values, side="left") - 1      # last week-end strictly before t
    ok = pos >= 0
    vals = np.full(len(c), np.nan)
    vals[ok] = sma.values[pos[ok]]
    s_prev[:] = vals
    return c / s_prev - 1


def v5_layer(ext_raw: dict, dates: pd.DatetimeIndex, cutoff: str):
    """Pinned v5 cycle-only BTC layer (plan section 3.1 / section 4), via v5's own code: compute_v5 on the v6.3 PIT panel
    builder (src/data_v63.build_panel_v63, src/strategy_v5.CycleAltStrategy, src/run_v63.v5_schedules; all unmodified).
    Returns ({seed: level array}, rf array, P5 dict). level = the cycle layer's target BTC exposure decided at the close of t,
    started 2019-01-01 (v5's walk-forward start) at 1.0."""
    from data_v63 import build_panel_v63
    from strategy_v5 import CycleAltStrategy, compute_v5
    from run_v63 import v5_schedules
    P5 = build_panel_v63(ext_raw, asof=pd.Timestamp(cutoff))
    V5 = compute_v5(dict(P5, cm=ext_raw["cm"]))
    idx = P5["index"]
    close = P5["close"]["BTC"].to_numpy(float)

    class _Stub:                                           # minimal engine view for the cycle layer only
        def __init__(s):
            s.close = close[:, None]; s.close_v = np.nan_to_num(pd.Series(close).ffill().to_numpy())[:, None]
            s.day_num = (idx - idx[0]).days.to_numpy(); s.qty = np.array([1.0])
        def value(s, px):
            return float(px[0])
    levels = {}
    i0 = int(idx.searchsorted(pd.Timestamp("2019-01-01")))
    for seed, sch in sorted(v5_schedules().items()):
        st = CycleAltStrategy(V5, ["BTC"], sch, idx)
        eng = _Stub(); st.reset(eng)
        lev = np.full(len(idx), np.nan)
        for i in range(i0, len(idx)):
            st.targets(i, eng)
            lev[i] = st.level
        levels[seed] = pd.Series(lev, index=idx).reindex(dates).to_numpy()
    rf = (P5["ext"]["dtb3"].reindex(dates).fillna(0.0) / 100.0 / 365.0).to_numpy()
    return levels, rf, P5


def build_panel(raw: dict, roles: dict, meta: dict, cutoff: str, ext_raw: dict | None = None, T5: int = 20,
                start: str = K.DATA_START, v5_levels: dict | None = None, rf: np.ndarray | None = None,
                fng: pd.Series | None = None, with_200w: bool = True) -> Panel:
    cutoff = str(min(pd.Timestamp(cutoff), pd.Timestamp(K.DATA_END)).date())
    dates = pd.date_range(start, cutoff, freq="D")
    assets = list(raw)
    assert assets[0] == "BTC"
    nD, nA = len(dates), len(assets)
    arr = lambda fill=np.nan: np.full((nD, nA), fill, dtype=float)
    O, H, L, C, V, lastc, zlow, nreal = arr(), arr(), arr(), arr(), arr(0.0), arr(), arr(), arr(0.0)
    real = np.zeros((nD, nA), dtype=bool)
    feats = {k: arr() for k in FEAT_COLS + ["px_maT5", "roc7", "l200w"]}
    series = {}
    for j, a in enumerate(assets):
        D, Z = raw[a]
        D = D[(D.index >= pd.Timestamp(start)) & (D.index <= pd.Timestamp(cutoff))] if len(D) else D
        if len(D) == 0:
            series[a] = None; continue
        F = asset_frame(D, T5)
        if with_200w:
            F["l200w"] = weekly_l200(D)
        series[a] = F
        pos = dates.get_indexer(F.index)
        O[pos, j], H[pos, j], L[pos, j], C[pos, j], V[pos, j] = D["open"], D["high"], D["low"], D["close"], D["volume"]
        real[pos, j] = True
        for k in feats:
            if k in F:
                feats[k][pos, j] = F[k].to_numpy()
        lc = pd.Series(np.nan, index=dates); lc.iloc[pos] = D["close"].to_numpy(); lastc[:, j] = lc.ffill().to_numpy()
        nr = np.zeros(nD); nr[pos] = 1; nreal[:, j] = np.cumsum(nr)
        if Z is not None and len(Z):
            Z = Z[(Z.index >= pd.Timestamp(start)) & (Z.index <= pd.Timestamp(cutoff))]
            zp = dates.get_indexer(Z.index); ok = zp >= 0
            zlow[zp[ok], j] = Z["low"].to_numpy(float)[ok]
    listing = np.array([np.datetime64(meta[a]["listing"]) for a in assets], dtype="datetime64[D]")
    cohort = np.array(["BTC" if a == "BTC" else cohort_of(meta[a]["year"], meta[a]["listing"]) for a in assets])
    role = np.array([roles[a] for a in assets])
    # cross-sectional: rs vs BTC (same date), and rs_univ_30_pct recomputed on the evaluated set only
    for n in (7, 30, 90):
        rc = feats[f"roc{n}"] if f"roc{n}" in feats else None
        if rc is None:
            continue
        feats[f"rs_btc_{n}"] = np.log1p(rc) - np.log1p(rc[:, [0]])
    listed = dates.values[:, None].astype("datetime64[D]") >= listing[None, :]
    ref = ((role == "disc") | (role == "BTC"))[None, :] & real & listed & np.isfinite(feats["roc30"])
    feats["rs_univ_30_pct"] = rank_vs_reference(feats["roc30"], ref)
    P = Panel(dates=dates, assets=assets, role=role, listing=listing, cohort=cohort, O=O, H=H, L=L, C=C, V=V, real=real,
              lastc=lastc, zlow=zlow, nreal=nreal, feats=feats, cutoff=cutoff)
    P.series = series
    P.listed = listed
    # macro inputs
    if ext_raw is not None and v5_levels is None:
        v5_levels, rf, _ = v5_layer(ext_raw, dates, cutoff)
    if ext_raw is not None and fng is None:
        f = ext_raw["fng"].copy(); f.index = f.index + pd.Timedelta(days=1)      # one calendar day lag (plan 5.3)
        fng = f
    P.ext["rf"] = rf if rf is not None else np.zeros(nD)
    P.ext["fng_lag1"] = (fng.reindex(dates).to_numpy(float) if fng is not None else np.full(nD, np.nan))
    P.ext["v5_levels"] = v5_levels or {}
    if v5_levels:
        cash = np.stack([np.nan_to_num(v, nan=1.0) < 1.0 for v in v5_levels.values()])
        P.ext["v5_cash"] = cash.sum(axis=0) * 2 > cash.shape[0]          # majority of the 3 published seeds (I-4)
    else:
        P.ext["v5_cash"] = np.zeros(nD, dtype=bool)
    return P


def rank_vs_reference(x: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Per-row percentile of x among reference cells (src/allcoin_features.add_relative ref_col semantics): a reference
    cell ranks among the reference ((lo+hi+1)/2/n); a non-reference cell is placed as if inserted ((lo+hi)/2/n)."""
    out = np.full(x.shape, np.nan)
    for i in range(x.shape[0]):
        r = np.sort(x[i, ref[i]])
        if len(r) == 0:
            continue
        v = x[i]; ok = np.isfinite(v)
        lo = np.searchsorted(r, v[ok], "left"); hi = np.searchsorted(r, v[ok], "right")
        isref = ref[i, ok]
        out[i, ok] = np.clip(np.where(isref, (lo + hi + 1) / 2 / len(r), (lo + hi) / 2 / len(r)), 0, 1)
    return out
