"""Synthetic markets for tests (no real data). Shapes and column names match the frozen snapshot files."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import constants as K


def market(seed=7, start=K.DATA_START, end=K.DATA_END, n_coins=8, usage=("ETH", "SOL", "OP", "ARB"), gaps=True) -> dict:
    rng = np.random.default_rng(seed)
    cal = pd.date_range(start, end, freq="D"); T = len(cal)
    t = np.arange(T)
    cyc = 0.9 * np.sin(2 * np.pi * t / 1460.0)                     # a 4-year synthetic cycle
    lr = rng.normal(0.0006, 0.03, T) + np.diff(np.r_[0.0, cyc]) * 1.0
    close = 300.0 * np.exp(np.cumsum(lr)); opn = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, 0.003, T))
    vol = np.full(T, 1e4)
    if gaps:
        vol[rng.choice(T, 6, replace=False)] = 0.0
    btc = pd.DataFrame(dict(open=opn, high=np.maximum(opn, close) * 1.01, low=np.minimum(opn, close) * 0.99, close=close, volume=vol), index=cal)
    mcal = pd.date_range("2010-07-18", end, freq="D")
    mv = pd.Series(np.exp(0.6 * np.sin(2 * np.pi * np.arange(len(mcal)) / 1460.0 + 0.3) + rng.normal(0, 0.05, len(mcal))), index=mcal)
    fcal = pd.date_range("2019-05-01", end, freq="D")
    funding = pd.Series(rng.normal(0.0002, 0.0004, len(fcal)), index=fcal)
    wcal = pd.date_range("2015-07-01", end, freq="D")
    wiki = pd.Series(np.exp(10 + 0.5 * np.sin(2 * np.pi * np.arange(len(wcal)) / 1460.0) + rng.normal(0, 0.1, len(wcal))), index=wcal)
    bd = pd.bdate_range("2010-01-01", end)
    dtb3 = pd.Series(np.clip(2 + np.cumsum(rng.normal(0, 0.02, len(bd))), 0, 6), index=bd)
    coins, llama = {}, {}
    names = list(usage) + [f"PX{i}" for i in range(n_coins - len(usage))]
    for k, s in enumerate(names):
        st = int(rng.integers(200, 2400))
        cl = rng.normal(0.0003, 0.05, T - st); cc = 20.0 * np.exp(np.cumsum(cl + 1.3 * lr[st:]))
        df = pd.DataFrame(dict(open=np.r_[cc[0], cc[:-1]], high=cc * 1.02, low=cc * 0.98, close=cc, volume=np.full(T - st, 1e3)), index=cal[st:])
        coins[s] = df
        if s in usage:
            lc = cal[st + 30:]
            llama[s] = {"fees": pd.Series(np.exp(8 + np.cumsum(rng.normal(0, 0.05, len(lc)))), index=lc),
                        "dex": pd.Series(np.exp(12 + np.cumsum(rng.normal(0, 0.05, len(lc)))), index=lc)}
    return dict(btc=btc, mvrv=mv, funding=funding, wiki=wiki, dtb3=dtb3, coins=coins, llama=llama, start=start, end=end)


def truncate(mk: dict, end: str) -> dict:
    e = pd.Timestamp(end); cut = lambda x: x[x.index <= e]
    return dict(mk, btc=cut(mk["btc"]), mvrv=cut(mk["mvrv"]), funding=cut(mk["funding"]), wiki=cut(mk["wiki"]), dtb3=cut(mk["dtb3"]),
                coins={s: cut(d) for s, d in mk["coins"].items() if len(cut(d))},
                llama={s: {k: cut(v) for k, v in d.items()} for s, d in mk["llama"].items()}, end=end)


def write_snapshot(mk: dict, root) -> None:
    """Write a synthetic market in the frozen snapshot's file layout (for loader tests)."""
    from pathlib import Path
    r = Path(root); (r / "universe").mkdir(parents=True, exist_ok=True); (r / "llama").mkdir(exist_ok=True)
    mk["btc"].rename_axis("date").to_csv(r / "coinbase_BTC.csv", float_format="%.10g")
    pd.DataFrame({"CapMVRVCur": mk["mvrv"], "PriceUSD": np.nan}).rename_axis("date").to_csv(r / "coinmetrics_BTC.csv")
    ts = "2026-11-30T02:02:54+00:00"
    pd.DataFrame({"funding_1d": mk["funding"], "hours": 24, "fetched_at": ts, "available_at": ts}).rename_axis("date").to_csv(r / "funding_deribit_BTC_daily.csv")
    pd.DataFrame({"views": mk["wiki"], "article": "Bitcoin", "fetched_at": ts, "available_at": ts}).rename_axis("date").to_csv(r / "wikipedia_pageviews_Bitcoin.csv")
    pd.DataFrame({"DTB3": mk["dtb3"]}).rename_axis("date").to_csv(r / "fred_DTB3.csv")
    for s, d in mk["coins"].items():
        d.rename_axis("date").to_csv(r / "universe" / f"cb_{s}.csv", float_format="%.10g")
    for s, d in mk["llama"].items():
        pd.DataFrame({"fees_usd": d["fees"], "fetched_at": ts, "as_of": ts, "source_url": "synthetic"}).rename_axis("date").to_csv(r / "llama" / f"{s}_fees.csv")
        pd.DataFrame({"volume_usd": d["dex"], "fetched_at": ts, "as_of": ts, "source_url": "synthetic"}).rename_axis("date").to_csv(r / "llama" / f"{s}_dex_volume.csv")
