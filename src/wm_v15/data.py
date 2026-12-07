"""Frozen-input loader and point-in-time panel for the WM v1.5 head-to-head.

Inputs (read-only, hash-verified):
  research/wm_universe_v1.csv (L27), audits/wm_split_v07/{discovery,holdout}_tokens.txt (L28),
  history/snapshots/wm_v15_frozen/cb_BTC.csv (L38),
  history/snapshots/wm_v15_code_frozen/ (byte copies of history/universe/cb_*.csv, coinmetrics_BTC_cycle.csv, fear_greed.csv,
  funding_deribit_BTC.csv, fred_DTB3.csv, fred_DGS10.csv, research/redflags.json, config/macro_events.json and the learning
  panel, taken 2026-11-29 17:56 CT and pinned in the 'WM CODE FROZEN' record).
Hard data cutoff DATA_END = 2026-11-28 is enforced here: no row dated later is ever returned.
Real candles only (volume > 0, close > 0): zero-volume / ffilled rows are never features or fills (plan section 6.7).
Holdout tokens are physically excluded unless the caller asks for the holdout path (plan section 5.5 loader rule).
"""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd

from . import constants as K

ROOT = Path(__file__).resolve().parents[2]
SNAP = ROOT / "history" / "snapshots" / "wm_v15_code_frozen"
BTC_SNAP = ROOT / "history" / "snapshots" / "wm_v15_frozen" / "cb_BTC.csv"
UNIVERSE = ROOT / "research" / "wm_universe_v1.csv"
DISC = ROOT / "audits" / "wm_split_v07" / "discovery_tokens.txt"
HOLD = ROOT / "audits" / "wm_split_v07" / "holdout_tokens.txt"


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _check(p, want):
    got = sha(p)
    if got != want:
        raise RuntimeError(f"input hash mismatch: {p} {got} != {want}")


def load_universe(verify=True) -> pd.DataFrame:
    if verify:
        _check(UNIVERSE, K.UNIVERSE_SHA)
    u = pd.read_csv(UNIVERSE, dtype=str, keep_default_na=False)
    return u


def load_lists(verify=True):
    if verify:
        _check(DISC, K.DISCOVERY_SHA); _check(HOLD, K.HOLDOUT_SHA)
    d = DISC.read_bytes().decode("ascii").split("\n"); h = HOLD.read_bytes().decode("ascii").split("\n")
    d = [x for x in d if x]; h = [x for x in h if x]
    assert len(d) == K.N_DISCOVERY and len(h) == K.N_HOLDOUT, "split list sizes"
    assert not set(d) & set(h), "discovery/holdout overlap"
    assert "BTC" not in d and "BTC" not in h and "UPI" not in d and "UPI" not in h
    return d, h


def _read_cb(path, cutoff) -> pd.DataFrame:
    d = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    d = d[~d.index.duplicated(keep="last")]
    return d[d.index <= pd.Timestamp(cutoff)]


def split_real(d: pd.DataFrame):
    """(real candles, zero-volume rows). Real = volume > 0 and close > 0."""
    vol = d["volume"].fillna(0)
    real = (vol > 0) & (d["close"] > 0)
    return d[real][["open", "high", "low", "close", "volume"]].astype(float), d[~real]


def load_asset_raw(ticker: str, cutoff: str, snap: Path = SNAP) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Canonical real-candle series for one universe ticker (merges spliced per plan section 5.5 / section 7)."""
    cutoff = min(pd.Timestamp(cutoff), pd.Timestamp(K.DATA_END))
    if ticker == "BTC":
        _check(BTC_SNAP, K.BTC_SNAPSHOT_SHA)
        return split_real(_read_cb(BTC_SNAP, cutoff))
    if ticker in K.MERGES:
        old, ratio = K.MERGES[ticker]
        new = _read_cb(snap / "universe" / f"cb_{ticker}.csv", cutoff)
        od = _read_cb(snap / "universe" / f"cb_{old}.csv", cutoff)
        first_new = new.index.min() if len(new) else pd.Timestamp.max
        od = od[od.index < first_new].copy()              # overlap uses the new ticker
        for c in ("open", "high", "low", "close"):
            od[c] = od[c] / ratio                         # old units -> new units (1 MKR = 23,520 SKY)
        od["volume"] = od["volume"] * ratio
        d = pd.concat([od, new]).sort_index()
        return split_real(d)
    return split_real(_read_cb(snap / "universe" / f"cb_{ticker}.csv", cutoff))


@dataclass
class Panel:
    dates: pd.DatetimeIndex
    assets: list
    role: np.ndarray                 # 'BTC' | 'disc' | 'hold'
    listing: np.ndarray              # datetime64[D] listing_date (first real candle) per asset
    cohort: np.ndarray               # listing year cohort label
    O: np.ndarray; H: np.ndarray; L: np.ndarray; C: np.ndarray; V: np.ndarray
    real: np.ndarray
    lastc: np.ndarray                # last real close on or before t (NaN before first)
    zlow: np.ndarray                 # low of a zero-volume row (HL1), NaN otherwise
    nreal: np.ndarray                # number of real closes <= t
    feats: dict = field(default_factory=dict)
    ext: dict = field(default_factory=dict)  # date-indexed series: rf, fng_lag1, v5 levels...
    cutoff: str = K.DATA_END

    def ix(self, a):
        return self.assets.index(a)


def universe_meta(u: pd.DataFrame) -> dict:
    m = {}
    for _, r in u.iterrows():
        if r["n_real_days_used"] in ("0", "") or r["stratum_key"] == "":
            continue                                      # UPI rule: no real candle -> excluded everywhere
        m[r["ticker"]] = dict(listing=r["listing_date"], year=int(r["listing_year"]), stratum=r["stratum_key"])
    return m


def cohort_of(year: int, listing: str) -> str:
    if pd.Timestamp(listing) > pd.Timestamp("2023-12-31"):
        return "after-2023"
    return "2015-2020" if year <= 2020 else str(year)


def load_real_inputs(cutoff: str, path: str = "discovery", snap: Path = SNAP, verify=True):
    """Raw per-asset frames for a run. path='discovery': BTC + 378 discovery names only (holdout physically excluded).
    path='holdout': BTC + discovery (for the frozen discovery-only regime / ranks) + holdout candidates."""
    if pd.Timestamp(cutoff) > pd.Timestamp(K.DATA_END):
        raise RuntimeError("cutoff after the frozen data end 2026-11-28")
    u = load_universe(verify); disc, hold = load_lists(verify)
    meta = universe_meta(u)
    names = ["BTC"] + sorted(disc) + (sorted(hold) if path == "holdout" else [])
    if path == "discovery":
        assert not set(names) & set(hold), "loader: holdout token on a discovery path"
    raw = {}
    for t in names:
        r, z = load_asset_raw(t, cutoff, snap)
        if t != "BTC" and len(r) and pd.Timestamp(meta[t]["listing"]) != r.index.min():
            raise RuntimeError(f"{t}: first real candle {r.index.min().date()} != universe listing_date {meta[t]['listing']}")
        raw[t] = (r, z)
    roles = {t: ("BTC" if t == "BTC" else "disc" if t in set(disc) else "hold") for t in names}
    meta["BTC"] = dict(listing=str(raw["BTC"][0].index.min().date()), year=2015, stratum="BTC")
    return raw, roles, meta


def load_ext_raw(cutoff: str, snap: Path = SNAP) -> dict:
    """Raw macro inputs (no lags applied here): exactly the v6.3 raw-dict layout so the pinned v5 code path is reused."""
    cut = pd.Timestamp(min(pd.Timestamp(cutoff), pd.Timestamp(K.DATA_END)))
    rd = lambda n: pd.read_csv(snap / n, parse_dates=["date"]).set_index("date").sort_index()
    cut_ = lambda s: s[s.index <= cut]
    cm_cols = ["PriceUSD", "CapMrktCurUSD", "CapMVRVCur", "SplyCur", "IssTotUSD", "FeeTotNtv", "HashRate"]
    btc = _read_cb(BTC_SNAP, cut)
    return {"btc": btc, "cm": cut_(rd("coinmetrics_BTC_cycle.csv")[cm_cols]), "fng": cut_(rd("fear_greed.csv")["fng"].dropna()),
            "funding": cut_(rd("funding_deribit_BTC.csv")["funding_1d"].dropna()),
            "dtb3": cut_(rd("fred_DTB3.csv")["DTB3"].dropna()), "dgs10": cut_(rd("fred_DGS10.csv")["DGS10"].dropna()), "alts": {}}
