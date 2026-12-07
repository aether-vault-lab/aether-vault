"""v6.3 point-in-time loader (PREREGISTRATION_r3.md section 1 + addendum C; reads the r3 DATA SNAPSHOT only).

* Coinbase-only: BTC from <snapshot>/history/coinbase_BTC.csv; alts from <snapshot>/history/universe/cb_*.csv (no Binance.US splice, no history/hourly).
* Zombie candles excluded: a candle with volume == 0 is treated as not traded (close/open NaN before the 3-day forward fill).
* Lags are defined HERE (LAGS_V63). config.LAGS is deliberately NOT used (it still says FRED +2 calendar days).
    Coin Metrics: value stamped d usable from d+1.  F&G, Deribit funding, Coinbase candles: usable on d (after the UTC close).
    FRED: value for date d usable from the 2nd US federal business day after d (Fri -> Tue; Fri before a Monday holiday -> Wed; Thu -> Mon).
* The engine panel holds BTC only (the v6.3 account trades BTC <-> cash); the alt universe is returned separately for breadth.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

ROOT = Path(__file__).resolve().parents[1]
# r3 / DATA SNAPSHOT: v6.3 reads ONLY the hash-verified read-only snapshot, never the live history/ (which its owner refreshes)
HIST = ROOT / "results" / "v6" / "v6.3" / "inputs_snapshot" / "history"
LIVE_HIST = ROOT / "history"          # not read by v6.3; kept only so tests can assert the loader never points here
LAGS_V63 = {"cm": 1, "fng": 0, "funding": 0, "candles": 0, "fred_business_days": 2}
FFILL_LIMIT = 3
PANEL_START = "2015-07-20"
CM_COLS = ["PriceUSD", "CapMrktCurUSD", "CapMVRVCur", "SplyCur", "IssTotUSD", "FeeTotNtv", "HashRate"]
_BDAY = CustomBusinessDay(calendar=USFederalHolidayCalendar())


def fred_usable_date(d) -> pd.Timestamp:
    """First calendar day on which a FRED value for date d may be used: the 2nd US federal business day after d."""
    return pd.Timestamp(d).normalize() + LAGS_V63["fred_business_days"] * _BDAY


def _read(name, cols=None, hist=None):
    df = pd.read_csv((hist or HIST) / name, parse_dates=["date"]).set_index("date").sort_index()
    return df if cols is None else df[cols]


def load_raw_v63(hist: Path | None = None) -> dict:
    """Raw files exactly as on disk (no lags applied here). hist: alternative directory with the same layout
    (the paper job's live data dir or a test dir); the module default is never changed."""
    h = Path(hist) if hist is not None else HIST
    raw = {"btc": _read("coinbase_BTC.csv", hist=h), "cm": _read("coinmetrics_BTC_cycle.csv", CM_COLS, hist=h),
           "fng": _read("fear_greed.csv", hist=h)["fng"].dropna(),
           "funding": _read("funding_deribit_BTC.csv", hist=h)["funding_1d"].dropna(),
           "dtb3": _read("fred_DTB3.csv", hist=h)["DTB3"].dropna(), "dgs10": _read("fred_DGS10.csv", hist=h)["DGS10"].dropna(),
           "alts": {}}
    for f in sorted((h / "universe").glob("cb_*.csv")):
        b = f.stem[3:]
        if b == "BTC":
            continue
        raw["alts"][b] = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
    return raw


def _stamp(s: pd.Series, usable_index: pd.DatetimeIndex, idx, asof, ffill_limit=FFILL_LIMIT):
    s = pd.Series(s.to_numpy(), index=usable_index)
    if asof is not None:
        s = s[s.index <= asof]
    s = s[~s.index.duplicated(keep="last")]
    return s.reindex(idx.union(s.index)).ffill(limit=ffill_limit).reindex(idx)


def cm_usable(raw, asof=None) -> pd.DataFrame:
    """Coin Metrics frame re-indexed by the day each value becomes usable (stamp + 1 d), cut at asof."""
    c = raw["cm"].copy()
    c.index = c.index + pd.Timedelta(days=LAGS_V63["cm"])
    if asof is not None:
        c = c[c.index <= pd.Timestamp(asof)]
    return c


def _candles(df: pd.DataFrame, idx, last):
    d = df[df.index <= last].copy()
    zombie = d["volume"].fillna(0) <= 0
    d.loc[zombie, ["open", "high", "low", "close"]] = np.nan       # zombie candle = not traded
    traded = d["close"].notna().reindex(idx, fill_value=False)
    c = d["close"].reindex(idx)
    prev_c = c.ffill(limit=FFILL_LIMIT)
    o = d["open"].reindex(idx)
    o = o.where(o.notna(), prev_c.shift(1).where(prev_c.notna()))
    return prev_c, o, d["high"].reindex(idx), d["low"].reindex(idx), d["volume"].reindex(idx), traded


def build_panel_v63(raw, asof=None, start=PANEL_START) -> dict:
    asof = pd.Timestamp(asof) if asof is not None else None
    btc = raw["btc"]
    last = btc.index.max() if asof is None else min(btc.index.max(), asof)
    idx = pd.date_range(start, last, freq="D")
    c, o, h, l, v, t = _candles(btc, idx, last)
    ext = pd.DataFrame(index=idx)
    ext["fng"] = _stamp(raw["fng"], raw["fng"].index + pd.Timedelta(days=LAGS_V63["fng"]), idx, asof)
    ext["funding_btc"] = _stamp(raw["funding"], raw["funding"].index + pd.Timedelta(days=LAGS_V63["funding"]), idx, asof)
    for k in ("dtb3", "dgs10"):
        s = raw[k]
        usable = pd.DatetimeIndex([fred_usable_date(d) for d in s.index])
        ext[k] = _stamp(s, usable, idx, asof, ffill_limit=None)
    alts_c, alts_t = {}, {}
    for a, df in raw["alts"].items():
        ac, _, _, _, _, at = _candles(df, idx, last)
        if at.any():
            alts_c[a], alts_t[a] = ac, at
    return {"index": idx, "asof": asof, "close": pd.DataFrame({"BTC": c}), "open": pd.DataFrame({"BTC": o}),
            "high": h, "low": l, "volume": pd.DataFrame({"BTC": v}), "traded": pd.DataFrame({"BTC": t}),
            "ext": ext, "cm": cm_usable(raw, asof),
            "alt_close": pd.DataFrame(alts_c, index=idx), "alt_traded": pd.DataFrame(alts_t, index=idx)}
