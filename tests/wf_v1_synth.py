"""Synthetic fixture repo for the wf_v1 tests. Every value is random (seeded); nothing here is market data. The fixture
uses the real relative paths under a temporary root, its own sha table, and sidecars, so the loader's allow-list,
sha checks, sidecar checks and forbidden-prefix rules run exactly as on the real repo."""
from __future__ import annotations
import gzip
import hashlib
import io
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wf_v1 import config as K          # noqa: E402
from wf_v1 import inputs as IO          # noqa: E402

REAL_ROOT = Path(__file__).resolve().parents[1]
CAL_START, CAL_END = "2016-06-01", "2025-06-30"
FIX_END = CAL_END


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _gbm(n, rng, mu=0.0006, vol=0.035, start=400.0, regimes=True):
    r = rng.normal(mu, vol, n)
    if regimes:
        for k in range(0, n, 300):                      # alternating drift regimes to make episodes happen
            r[k:k + 150] += rng.choice([-1, 1]) * 0.004
    return start * np.exp(np.cumsum(r))


def daily_frame(cal, close, rng, first_real=None, last_real=None):
    o = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.002, len(cal)))
    hi = np.maximum(o, close) * (1 + np.abs(rng.normal(0, 0.01, len(cal))))
    lo = np.minimum(o, close) * (1 - np.abs(rng.normal(0, 0.01, len(cal))))
    vol = np.abs(rng.normal(1000, 200, len(cal))) + 1
    real = np.ones(len(cal), bool)
    if first_real is not None:
        real &= cal >= pd.Timestamp(first_real)
    if last_real is not None:
        real &= cal <= pd.Timestamp(last_real)
    vol = np.where(real, vol, 0.0)
    return pd.DataFrame({"date": cal.strftime("%Y-%m-%d"), "open": o, "high": hi, "low": lo, "close": close, "volume": vol})


def build(root: Path, seed=11, cal_start=CAL_START, cal_end=CAL_END, kraken_zero_dates=("2022-03-23", "2023-07-09")) -> IO.Ctx:
    root = Path(root)
    rng = np.random.default_rng(seed)
    cal = pd.date_range(cal_start, cal_end, freq="D")
    pins = {}
    side = {}

    def put(name, rel, b: bytes, tf, sidecar=True):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
        pins[name] = (rel, _sha(b), tf)
        if sidecar:
            sb = f"{_sha(b)}  {Path(rel).name}\n".encode()
            (root / (rel + ".sha256")).write_bytes(sb)
            side[rel + ".sha256"] = _sha(sb)

    def pq(df):
        bio = io.BytesIO(); df.to_parquet(bio, index=False); return bio.getvalue()

    # plan (the real pinned text; needed by plan_text for printed strings)
    put("plan", K.PLAN_PATH, (REAL_ROOT / K.PLAN_PATH).read_bytes(), "meta", sidecar=False)

    # candles
    btc = _gbm(len(cal), rng, mu=0.0016, start=600.0)
    frames = {"BTC": daily_frame(cal, btc, rng),
              "ETH": daily_frame(cal, btc * 0.02 * np.exp(np.cumsum(rng.normal(0, 0.02, len(cal)))), rng, first_real="2016-05-20"),
              "SOL": daily_frame(cal, btc * 0.002 * np.exp(np.cumsum(rng.normal(0, 0.03, len(cal)))), rng, first_real="2021-06-17"),
              "AAA": daily_frame(cal, _gbm(len(cal), rng, start=5.0, vol=0.05), rng, first_real="2017-01-01"),
              "BBB": daily_frame(cal, _gbm(len(cal), rng, start=2.0, vol=0.05), rng, first_real="2017-06-01"),
              "DDD": daily_frame(cal, _gbm(len(cal), rng, start=1.0, vol=0.05), rng, first_real="2017-03-01", last_real="2021-01-15")}
    frames["BBB"].loc[1500:1510, "volume"] = 0.0          # a listed-life gap (the coin comes back): never haircut
    man_rows = []
    for t, f in frames.items():
        rel = f"{K.CANDLE_DIR}/cb_{t}.csv"
        txt = "date,open,high,low,close,volume\n" + "\n".join(
            ",".join([r.date] + [repr(float(x)) for x in (r.open, r.high, r.low, r.close, r.volume)]) for r in f.itertuples())
        b = (txt + "\n").encode()
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b)
        rows = [l.split(",") for l in txt.splitlines()[1:]]
        canon = _sha("\n".join(",".join(r) for r in rows if r[0] <= FIX_END).encode())
        man_rows.append(dict(ticker=t, pin_file=rel, pin_file_sha256=_sha(b), canon_sha256_thru_20261128=canon))
    put("candle_manifest", f"{K.PIN_DIR}/candle_pin_manifest.csv", pd.DataFrame(man_rows).to_csv(index=False).encode(), "meta")

    # universe as-of (members_eligible_200 from real-candle counts)
    cnt = {t: np.cumsum(f["volume"].to_numpy() > 0) for t, f in frames.items()}
    mem = [" ".join(t for t in frames if frames[t]["volume"].iloc[i] > 0 and cnt[t][i] >= 200) for i in range(len(cal))]
    U = pd.DataFrame({"date": cal.strftime("%Y-%m-%d"), "members_eligible_200": mem})
    put("universe_asof_daily", f"{K.PIN_DIR}/universe_asof_daily.csv.gz", gzip.compress(U.to_csv(index=False).encode(), mtime=0), "meta")
    put("universe_asof_intervals", f"{K.PIN_DIR}/universe_asof_intervals.csv", b"ticker,listing_date,delist_last_real_candle_date\nBTC,2015-07-20,NA\nDDD,2017-03-01,2021-01-15\nAAA,2017-01-01,NA\n"
        b"ETH,2016-05-20,NA\nSOL,2021-06-17,NA\nBBB,2017-06-01,NA\n", "meta")
    put("fill_session_pin", f"{K.PIN_DIR}/fill_price_session_pin.json", json.dumps({"fixture": True}).encode(), "meta")
    put("pins_readme", f"{K.PIN_DIR}/PINS_README.md", b"fixture\n", "meta")

    # daily side inputs
    cm_idx = pd.date_range("2010-07-18", cal_end, freq="D")
    p = _gbm(len(cm_idx), rng, mu=0.002, vol=0.04, start=0.05)
    cm = pd.DataFrame({"date": cm_idx.strftime("%Y-%m-%d"), "PriceUSD": p, "CapMrktCurUSD": p * 1.6e7,
                       "CapMVRVCur": 1.5 + 0.8 * np.sin(np.arange(len(cm_idx)) / 300), "SplyCur": 1.6e7,
                       "IssTotUSD": p * 1800, "FeeTotNtv": 50.0, "HashRate": 1.0})
    put("coinmetrics_BTC_cycle", K.PINS["coinmetrics_BTC_cycle"][0], cm.to_csv(index=False).encode(), "daily", sidecar=False)
    cmb = cm.assign(SplyExNtv=2.0e6 + 1e5 * np.sin(np.arange(len(cm_idx)) / 150))   # D-3 (ex_sply); extra column only
    put("coinmetrics_BTC", K.PINS["coinmetrics_BTC"][0], cmb.to_csv(index=False).encode(), "daily")
    fidx = pd.date_range("2018-02-01", cal_end, freq="D")
    fng = np.clip(50 + 30 * np.sin(np.arange(len(fidx)) / 40) + rng.normal(0, 8, len(fidx)), 0, 100).round()
    put("fear_greed", K.PINS["fear_greed"][0], pd.DataFrame({"date": fidx.strftime("%Y-%m-%d"), "fng": fng}).to_csv(index=False).encode(), "daily", sidecar=False)
    bidx = pd.bdate_range("2015-01-01", cal_end)
    put("dtb3", K.PINS["dtb3"][0], pd.DataFrame({"date": bidx.strftime("%Y-%m-%d"), "DTB3": 1.5}).to_csv(index=False).encode(), "daily")
    didx = pd.date_range("2019-05-01", cal_end, freq="D")
    put("funding_deribit_daily", K.PINS["funding_deribit_daily"][0],
        pd.DataFrame({"date": didx.strftime("%Y-%m-%d"), "funding_1d": rng.normal(0.0003, 0.0004, len(didx)), "hours": 24}).to_csv(index=False).encode(), "daily")
    real_sched = pd.read_csv(REAL_ROOT / "results/v5/walkforward_schedules.csv", nrows=1)
    rows = []
    for y in range(2019, 2023):
        r = {c: real_sched[c].iloc[0] for c in real_sched.columns}
        for c in real_sched.columns:
            if c.startswith(("wt_", "wb_")):
                r[c] = float(rng.uniform(0.1, 0.8))
        r.update(seed=42, variant="cycle_only (BTC<->cash)", trade_year=y, fit="fixture", top_th=0.55, bot_th=0.5, smooth=1)
        rows.append(r)
    put("v5_schedule", K.PINS["v5_schedule"][0], pd.DataFrame(rows).to_csv(index=False).encode(), "meta", sidecar=False)

    # hourly E3 legs (from 2020-06-01)
    h0 = pd.Timestamp("2020-06-01", tz="UTC")
    hidx = pd.date_range(h0, pd.Timestamp(cal_end, tz="UTC") + pd.Timedelta(hours=23), freq="h")
    dclose = pd.Series(btc, index=cal.tz_localize("UTC")).reindex(hidx, method="ffill").to_numpy()
    prem = 0.002 * np.sin(np.arange(len(hidx)) / 500) + rng.normal(0, 0.0005, len(hidx))
    cb = dclose * (1 + rng.normal(0, 0.001, len(hidx)))
    vis = cb / (1 + prem)

    def hourly(close, idx):
        return pd.DataFrame({"ts": idx, "close": close, "available_at": idx + pd.Timedelta(hours=1)})
    put("e3_coinbase_btc_1h", K.PINS["e3_coinbase_btc_1h"][0], pq(hourly(cb, hidx)), "hourly")
    put("e3_vision_btc_1h", K.PINS["e3_vision_btc_1h"][0], pq(hourly(vis, hidx)), "hourly")
    u = 1 + rng.normal(0, 0.0005, len(hidx))
    put("e3_usdt_bitfinex_1h", K.PINS["e3_usdt_bitfinex_1h"][0], pq(hourly(u, hidx)), "hourly")
    m = hidx >= pd.Timestamp("2021-05-03", tz="UTC")
    put("e3_usdt_coinbase_1h", K.PINS["e3_usdt_coinbase_1h"][0], pq(hourly(u[m] + 0.0002, hidx[m])), "hourly")
    keep = m & (rng.random(len(hidx)) > 0.03)
    put("e3_usdt_bitstamp_1h", K.PINS["e3_usdt_bitstamp_1h"][0], pq(hourly(np.where(rng.random(keep.sum()) < 0.001, 9.0, u[keep]), hidx[keep])), "hourly")
    mk = hidx >= hidx[-1] - pd.Timedelta(days=30)
    put("e3_usdt_kraken_1h", K.PINS["e3_usdt_kraken_1h"][0], pq(hourly(u[mk] - 0.0001, hidx[mk])), "hourly")

    # H-026 inputs
    fidx8 = pd.date_range("2020-01-01", pd.Timestamp(cal_end, tz="UTC") + pd.Timedelta(hours=16), freq="8h", tz="UTC") \
        if False else pd.date_range(pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp(cal_end, tz="UTC") + pd.Timedelta(hours=16), freq="8h")
    fr = rng.normal(0.00005, 0.0002, len(fidx8))
    put("funding_binance", K.PINS["funding_binance"][0],
        pq(pd.DataFrame({"ts_utc": fidx8, "funding_rate": fr, "interval_hours": 8, "fetched_at": pd.Timestamp("2026-11-27", tz="UTC"), "late_filled": None})), "8h")
    oidx = pd.date_range(pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp(cal_end, tz="UTC") + pd.Timedelta(hours=23), freq="h")
    oi = 1e5 * np.exp(np.cumsum(rng.normal(0, 0.004, len(oidx))))
    oi[rng.random(len(oidx)) < 0.01] = 0.0
    put("binance_metrics", K.PINS["binance_metrics"][0], pq(pd.DataFrame({"ts_utc": oidx, "sum_open_interest": oi})), "hourly")
    kidx = pd.date_range(pd.Timestamp("2021-01-01", tz="UTC"), pd.Timestamp(cal_end, tz="UTC"), freq="D")
    kv = np.abs(rng.lognormal(2, 1.2, len(kidx)))
    for d in kraken_zero_dates:
        j = kidx.get_indexer([pd.Timestamp(d, tz="UTC")])[0]
        if j >= 0:
            kv[j] = 0.0
    put("kraken_liq", K.PINS["kraken_liq"][0], pq(pd.DataFrame({"ts_utc": kidx, "value": kv})), "daily")
    sidx = pd.date_range(pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp(cal_end, tz="UTC"), freq="D")
    put("stablecoin", K.PINS["stablecoin"][0], pq(pd.DataFrame({"ts_utc": sidx, "circulating_usd": 1e10 * np.exp(np.cumsum(rng.normal(0.001, 0.003, len(sidx))))})), "daily")
    put("usdt_gaps", K.PINS["usdt_gaps"][0], b"source,start,end,hours\n", "meta")

    # DE manifests over the fixture pins
    for man, names in K.MANIFEST_PINS.items():
        rows = [dict(path=pins[n][0], sha256=pins[n][1], data_rows=1) for n in names]
        put(man, K.PINS[man][0], pd.DataFrame(rows).to_csv(index=False).encode(), "meta")
    for n in ("wf_inputs_readme", "wf_inputs_addendum1_readme"):
        put(n, K.PINS[n][0], b"fixture readme\n", "meta")
    # D-3 adapter pins (option A): DGS10 and the DE's D-3 input manifest over every D-3 read
    put("d3_fred_dgs10", K.PINS["d3_fred_dgs10"][0], pd.DataFrame({"date": bidx.strftime("%Y-%m-%d"), "DGS10": 2.0 + 0.5 * np.sin(np.arange(len(bidx)) / 200)}).to_csv(index=False).encode(), "daily", sidecar=False)
    d3_rows = [dict(path=f"{K.CANDLE_DIR}/cb_{t}.csv", sha256=r["pin_file_sha256"]) for t, r in zip(frames, man_rows)]
    d3_rows += [dict(path=pins[n][0], sha256=pins[n][1]) for n in ("fear_greed", "coinmetrics_BTC", "funding_deribit_daily", "d3_fred_dgs10", "dtb3", "coinmetrics_BTC_cycle")]
    put("d3_input_manifest", K.PINS["d3_input_manifest"][0], pd.DataFrame(d3_rows).to_csv(index=False).encode(), "meta", sidecar=False)
    assert set(pins) == set(K.PINS), set(K.PINS) ^ set(pins)
    return IO.Ctx(root=root, pins=pins, sidecars=side, data_end=FIX_END)


def fixture_cal(cal_start=CAL_START, cal_end=CAL_END):
    return pd.date_range(cal_start, cal_end, freq="D")
