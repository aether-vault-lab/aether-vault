"""Aether Vault v6 cycle signals: top signals that adapt to shrinking cycle peaks.

Everything is point-in-time. Coin Metrics values are re-stamped +1 day (same as v5), and when `asof`
is given nothing published after it is used.

Cycle peaks (the "previous completed cycle"):
  A cycle peak is a new all-time high in BTC price (Coin Metrics PriceUSD) that is later followed by a
  >= 50% drawdown from it. It only counts from the CONFIRMATION day (the first day price closes
  <= 50% of that ATH). The peak value of a metric X for that cycle is max(X) over the window
  (previous confirmation day, this confirmation day]. Before a peak is confirmed, the strategy only
  knows the peaks of earlier cycles. With BTC data the confirmed peaks are the ATHs of 2011-06,
  2013-04, 2013-12, 2017-12, 2021-04, 2021-11 and 2025-10 (each usable only after its confirmation).

Families of new top signals (metrics X in mvrv_z, mayer, mvrv, puell):
  pp_X   = X / (X's peak in the most recent confirmed cycle)             (fraction of previous peak)
  dk_X   = X / (expected next peak), expected = prev_peak * clip(prev_peak / prev_prev_peak, 0.3, 1)
           (a threshold that decays at the rate the last two cycle peaks shrank)
  pct_X  = rank of today's X within the last 4 years (1460 days, min 730) - rolling percentile
  div_X  (X in mvrv, mvrv_z) = bearish divergence: price within 5% of its all-time high while X is
           well below its own 365-day max: ramp (0.95 - X/max365(X)) / 0.25, clipped to 0..1
  lth    = long-term-holder spending PROXY: 30-day growth of realized cap (market cap / MVRV, both free
           Coin Metrics Community metrics) as a fraction of its previous-cycle peak. Realized cap rises
           when old coins move at higher prices (holders distributing into strength). It is NOT a true
           LTH metric (age-banded supply / SOPR are paid metrics, not in history/).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

PEAK_METRICS = ["mvrv_z", "mayer", "mvrv", "puell"]
CONFIRM_DD = 0.5
PCT_WIN, PCT_MIN = 1460, 730


def base_metrics(cm: pd.DataFrame, asof=None) -> pd.DataFrame:
    """Same formulas as v5 cycle.cycle_signals, on Coin Metrics' own (lagged) daily index."""
    c = cm.copy()
    c.index = c.index + pd.Timedelta(days=1)
    if asof is not None:
        c = c[c.index <= pd.Timestamp(asof)]
    p = c["PriceUSD"]
    mcap, mvrv, sply = c["CapMrktCurUSD"], c["CapMVRVCur"], c["SplyCur"]
    rcap = mcap / mvrv
    s = pd.DataFrame(index=c.index)
    s["price"] = p
    s["mvrv"] = mvrv
    s["mvrv_z"] = (mcap - rcap) / mcap.expanding(min_periods=365).std()
    s["mayer"] = p / p.rolling(200, min_periods=200).mean()
    rev = c["IssTotUSD"] + c["FeeTotNtv"].fillna(0) * p
    s["puell"] = rev / rev.rolling(365, min_periods=365).mean()
    s["rcap_mom"] = rcap / rcap.shift(30) - 1
    return s[s["price"].notna()]


def confirmed_peaks(price: pd.Series, dd=CONFIRM_DD):
    """Online: list of (peak_date, peak_price, confirm_date). A peak is an all-time high followed by a
    close <= (1-dd) * that ATH; the next peak must be a NEW all-time high above it."""
    out = []
    ath, ath_d, armed = -np.inf, None, False
    for d, x in price.items():
        if x > ath:
            ath, ath_d, armed = x, d, True
        elif armed and x <= (1 - dd) * ath:
            out.append((ath_d, ath, d))
            armed = False          # wait for a new ATH before the next peak can be confirmed
    return out


def v6_features(cm: pd.DataFrame, index: pd.DatetimeIndex, asof=None):
    """Returns (features DataFrame on `index`, peaks list). Raw, un-ramped values."""
    s = base_metrics(cm, asof)
    peaks = confirmed_peaks(s["price"])
    cols = PEAK_METRICS + ["rcap_mom"]
    n = len(s)
    ref = pd.DataFrame(np.nan, index=s.index, columns=cols)      # previous confirmed cycle's peak
    ref2 = pd.DataFrame(np.nan, index=s.index, columns=cols)     # the cycle before that
    ref_date = pd.Series(pd.NaT, index=s.index)
    prev_conf = s.index[0] - pd.Timedelta(days=1)
    hist = []
    for pk_d, pk_px, conf in peaks:
        w = s[(s.index > prev_conf) & (s.index <= conf)]
        hist.append((conf, w[cols].max(), pk_d))
        prev_conf = conf
    for k, (conf, mx, pk_d) in enumerate(hist):
        m = s.index >= conf
        ref.loc[m, cols] = mx.values
        ref_date[m] = pk_d
        if k > 0:
            ref2.loc[m, cols] = hist[k - 1][1].values
        else:
            ref2.loc[m, cols] = np.nan
    f = pd.DataFrame(index=s.index)
    for x in PEAK_METRICS:
        f[f"pp_{x}"] = s[x] / ref[x]
        decay = (ref[x] / ref2[x]).clip(0.3, 1.0)
        f[f"dk_{x}"] = s[x] / (ref[x] * decay)
        f[f"pct_{x}"] = s[x].rolling(PCT_WIN, min_periods=PCT_MIN).rank(pct=True)
    near_ath = s["price"] >= 0.95 * s["price"].cummax()
    for x in ("mvrv", "mvrv_z"):
        rel = s[x] / s[x].rolling(365, min_periods=365).max()
        f[f"div_{x}"] = (((0.95 - rel) / 0.25).clip(0, 1) * near_ath).where(rel.notna())
    f["lth_proxy"] = s["rcap_mom"] / ref["rcap_mom"]
    f["ref_peak_days"] = (s.index.to_series() - ref_date).dt.days
    f = f.reindex(index.union(f.index)).ffill(limit=3).reindex(index)
    return f, peaks


PP_KEYS = [f"pp_{x}" for x in PEAK_METRICS]
DK_KEYS = [f"dk_{x}" for x in PEAK_METRICS]
PCT_KEYS = [f"pct_{x}" for x in PEAK_METRICS]
DIV_KEYS = ["div_mvrv", "div_mvrv_z"]
FAMILIES = {"fam_pp": PP_KEYS, "fam_dk": DK_KEYS, "fam_pct": PCT_KEYS, "fam_div": DIV_KEYS, "fam_lth": ["lth_proxy"]}
NEW_TOP_KEYS = list(FAMILIES)

# fixed flag thresholds for the per-cycle event study (chosen as round numbers, NOT fitted)
FLAG_RULES = {
    **{f"{k}>=0.7": (k, 0.7) for k in PP_KEYS}, **{f"{k}>=1.0": (k, 1.0) for k in DK_KEYS},
    **{f"{k}>=0.98": (k, 0.98) for k in PCT_KEYS}, **{f"{k}>=0.5": (k, 0.5) for k in DIV_KEYS},
    "lth_proxy>=0.7": ("lth_proxy", 0.7),
}


def family_ramps(f: pd.DataFrame, pp_hot: float, dk_hot: float, pct_hot: float) -> pd.DataFrame:
    """Graded 0..1 family scores. Each family = mean of its AVAILABLE members' ramps."""
    def ramp(x, warm, hot):
        return ((x - warm) / (hot - warm)).clip(0, 1)
    r = {}
    for k in PP_KEYS: r[k] = ramp(f[k], pp_hot - 0.3, pp_hot)
    for k in DK_KEYS: r[k] = ramp(f[k], dk_hot - 0.3, dk_hot)
    for k in PCT_KEYS: r[k] = ramp(f[k], pct_hot - 0.1, pct_hot)
    for k in DIV_KEYS: r[k] = f[k]
    r["lth_proxy"] = ramp(f["lth_proxy"], pp_hot - 0.3, pp_hot)
    r = pd.DataFrame(r)
    return pd.DataFrame({fam: r[ks].mean(axis=1, skipna=True) for fam, ks in FAMILIES.items()})
