"""Load the frozen snapshot (history/snapshots/cs_v02_frozen/, pinned in L46 and re-pinned by CS V03 FROZEN), truncated at
`end` BEFORE any feature is computed (seal, W-1). Every frame is asserted to end on or before `end`."""
from __future__ import annotations
from pathlib import Path
import pandas as pd
from . import constants as K


def _read(p: Path, end) -> pd.DataFrame:
    d = pd.read_csv(p, parse_dates=["date"]).set_index("date").sort_index()
    d = d[~d.index.duplicated(keep="last")]
    return d[d.index <= pd.Timestamp(end)]


def discovery() -> list[str]:
    return [s.strip() for s in K.DISCOVERY.read_text().split() if s.strip()]


def load(end: str, snap: Path = K.SNAP, tokens=None) -> dict:
    e = pd.Timestamp(end)
    btc = _read(snap / "coinbase_BTC.csv", e)[["open", "high", "low", "close", "volume"]]
    cm = _read(snap / "coinmetrics_BTC.csv", e)
    fu = _read(snap / "funding_deribit_BTC_daily.csv", e)
    wk = _read(snap / "wikipedia_pageviews_Bitcoin.csv", e)
    dt = _read(snap / "fred_DTB3.csv", e)
    toks = tokens if tokens is not None else discovery()
    coins = {}
    for s in toks:
        f = snap / "universe" / f"cb_{s}.csv"
        if f.exists() and s not in K.EXCLUDE:
            d = _read(f, e)[["open", "high", "low", "close", "volume"]]
            if len(d):
                coins[s] = d
    llama = {}
    for s in K.USAGE_LIST:
        ff, fd = snap / "llama" / f"{s}_fees.csv", snap / "llama" / f"{s}_dex_volume.csv"
        if ff.exists() and fd.exists():
            llama[s] = {"fees": _read(ff, e)["fees_usd"], "dex": _read(fd, e)["volume_usd"]}
    mk = dict(btc=btc, mvrv=cm["CapMVRVCur"].dropna(), funding=fu["funding_1d"].dropna(), wiki=wk["views"].dropna(),
              dtb3=pd.to_numeric(dt["DTB3"], errors="coerce").dropna(), coins=coins, llama=llama, start=K.DATA_START, end=str(e.date()))
    assert_end(mk, e)
    return mk


def assert_end(mk: dict, e) -> None:
    e = pd.Timestamp(e)
    series = [mk["btc"], mk["mvrv"], mk["funding"], mk["wiki"], mk["dtb3"], *mk["coins"].values()]
    series += [x for d in mk["llama"].values() for x in d.values()]
    for s in series:
        if len(s) and s.index.max() > e:
            raise AssertionError("seal: a frame extends past the truncation date")


def v5_levels(end: str):
    """v5 cycle-only seed levels via the pinned WM code path (src/wm_v15/features.v5_layer on its frozen snapshot), cut at `end`."""
    import sys
    sys.path.insert(0, str(K.ROOT / "src"))
    from wm_v15.data import load_ext_raw
    from wm_v15.features import v5_layer
    dates = pd.date_range("2019-01-01", end, freq="D")
    lv, _, _ = v5_layer(load_ext_raw(end), dates, end)
    return {int(k): v for k, v in lv.items()}, dates
