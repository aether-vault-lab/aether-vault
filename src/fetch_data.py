"""Download real, free, public daily history into ../history/ as CSV.

Sources (all public, no API key):
  - Coinbase Exchange public candles   https://api.exchange.coinbase.com/products/{ID}/candles
  - alternative.me Crypto Fear & Greed https://api.alternative.me/fng/
  - Deribit perpetual funding history  https://www.deribit.com/api/v2/public/get_funding_rate_history
  - Coin Metrics Community API (MVRV)  https://community-api.coinmetrics.io/v4/
  - FRED (10y Treasury, 3m T-bill)     https://fred.stlouisfed.org/graph/fredgraph.csv

Each file records the source URL in history/SOURCES.json along with fetch time.
Usage: python src/fetch_data.py            (re-downloads the vendor set, ~2-4 min; existing daily rows are not overwritten)
"""
from __future__ import annotations
import json, time, sys, io
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import requests
import append_only  # first-seen / append-only writer

VERSION = "1.1"  # 2026-12-06: never full-overwrite existing daily CSVs (legacy to_csv retired)

ROOT = Path(__file__).resolve().parents[1]
HIST = ROOT / "history"
HIST.mkdir(exist_ok=True)
UA = {"User-Agent": "aether-vault-research/0.1"}
SOURCES: dict[str, dict] = {}

# Coinbase-listed assets (current or former). Survivorship caveat documented in DESIGN.md.
# The first 13 are config.ASSETS (v4 panel). The next 6 are holdings/score-path tokens that
# previously only lived in history/universe/cb_*.csv; score_due.py prefers history/coinbase_<T>.csv.
# Do not add them to config.ASSETS — that would change the v4 model panel.
COINBASE_PRODUCTS = ["BTC-USD", "ETH-USD", "LTC-USD", "BCH-USD", "ETC-USD", "XLM-USD",
                     "LINK-USD", "ADA-USD", "SOL-USD", "DOGE-USD", "AVAX-USD", "DOT-USD", "UNI-USD",
                     "HYPE-USD", "ONDO-USD", "FET-USD", "RENDER-USD", "TAO-USD", "VIRTUAL-USD"]


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _save(path, df, name, url, **kw):
    """Core daily file writer. Always merge via append_only.merge_daily_csv: first-seen rows are kept,
    revisions are logged to history/revisions/ and are NOT written. A schema mismatch raises so the
    step shows FAILED.

    The flag-off legacy path (df.to_csv full overwrite of the re-fetch) is retired. That path is
    what rewrote history/coinbase_BTC.csv (and other core dailies) on nightly runs before
    2026-12-06, including the bad 2026-11-13 BTC close. If flag `core` is missing, we still merge
    (fail closed) and print a warning; we never fall back to a full overwrite.
    """
    if not append_only.enabled("core", path):
        print("  WARNING: append_only flag `core` is off; refusing legacy overwrite, using merge_daily_csv anyway")
    S = append_only.merge_daily_csv(path, df, source=name, url=url, **kw)
    print("  " + append_only.summary_line(S))
    if S["error"]:
        raise RuntimeError(S["error"])
    return S


def get(url, params=None, tries=5, timeout=60):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 429:
                time.sleep(2 + 2 * i); continue
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if i == tries - 1:
                raise
            time.sleep(1 + 2 * i)


def note(name, url, rows, first, last):
    SOURCES[name] = {"url": url, "rows": int(rows), "first": str(first), "last": str(last),
                     "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    print(f"  {name}: {rows} rows {first} .. {last}")


def fetch_coinbase(pid: str):
    url = f"https://api.exchange.coinbase.com/products/{pid}/candles"
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    rows, empty_streak = [], 0
    cur_end = end
    while True:
        start = cur_end - timedelta(days=300)
        r = get(url, {"granularity": 86400, "start": start.isoformat(), "end": cur_end.isoformat()})
        data = r.json()
        if not data:
            empty_streak += 1
            if empty_streak >= 2:
                break
        else:
            empty_streak = 0
            rows.extend(data)
        cur_end = start
        if cur_end.year < 2014:
            break
        time.sleep(0.35)  # public rate limit ~3-10 req/s
    df = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
    df["date"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
    df = df.drop(columns="time").drop_duplicates("date").sort_values("date")
    # drop today's still-forming candle
    df = df[df["date"] < pd.Timestamp(end.date())]
    df = df[["date", "open", "high", "low", "close", "volume"]]
    sym = pid.split("-")[0]
    _save(HIST / f"coinbase_{sym}.csv", df, f"coinbase_{sym}", url)
    note(f"coinbase_{sym}", url, len(df), df.date.min().date(), df.date.max().date())


def fetch_fng():
    url = "https://api.alternative.me/fng/"
    d = get(url, {"limit": 0, "format": "json"}).json()["data"]
    df = pd.DataFrame(d)
    df["date"] = pd.to_datetime(df["timestamp"].astype(int), unit="s").dt.normalize()
    df["fng"] = df["value"].astype(float)
    df = df[["date", "fng"]].drop_duplicates("date").sort_values("date")
    _save(HIST / "fear_greed.csv", df, "fear_greed", url)
    note("fear_greed", url, len(df), df.date.min().date(), df.date.max().date())


def fetch_deribit_funding(inst: str, sym: str):
    url = "https://www.deribit.com/api/v2/public/get_funding_rate_history"
    t0 = datetime(2018, 8, 1, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    recs = []
    while t0 < now:
        t1 = min(t0 + timedelta(days=30), now)
        r = get(url, {"instrument_name": inst, "start_timestamp": int(t0.timestamp() * 1000),
                      "end_timestamp": int(t1.timestamp() * 1000)})
        recs.extend(r.json().get("result", []))
        t0 = t1
        time.sleep(0.15)
    df = pd.DataFrame(recs)
    if df.empty:
        print(f"  deribit {inst}: no data"); return
    df["ts"] = pd.to_datetime(df["timestamp"], unit="ms")
    df = df.drop_duplicates("timestamp")
    # interest_1h = realised funding for that hour. Daily funding = sum of hourly (bucket by UTC day of the hour END).
    df["date"] = (df["ts"] - pd.Timedelta(milliseconds=1)).dt.normalize()
    daily = df.groupby("date").agg(funding_1d=("interest_1h", "sum"), hours=("interest_1h", "size")).reset_index()
    daily = daily[daily["hours"] >= 20]  # drop partial days
    # today (UTC) is a partial day: never appended (a first-seen partial value would be kept forever)
    _save(HIST / f"funding_deribit_{sym}.csv", daily, f"funding_deribit_{sym}", url, exclude_key_ge=_today_utc())
    note(f"funding_deribit_{sym}", url, len(daily), daily.date.min().date(), daily.date.max().date())


def fetch_coinmetrics(assets=("btc", "eth"), metrics=("CapMVRVCur", "PriceUSD", "AdrActCnt",
                      "FlowInExNtv", "FlowOutExNtv", "SplyExNtv", "TxCnt")):
    url = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
    params = {"assets": ",".join(assets), "metrics": ",".join(metrics), "frequency": "1d",
              "page_size": 10000, "paging_from": "start"}
    out = []
    r = get(url, params).json()
    out.extend(r["data"])
    while r.get("next_page_url"):
        r = get(r["next_page_url"]).json()
        out.extend(r["data"])
    df = pd.DataFrame(out)
    df["date"] = pd.to_datetime(df["time"].str[:10])
    for a in assets:
        sub = df[df.asset == a][["date"] + [m for m in metrics if m in df.columns]].copy()
        for m in metrics:
            if m in sub.columns:
                sub[m] = pd.to_numeric(sub[m], errors="coerce")
        _save(HIST / f"coinmetrics_{a.upper()}.csv", sub, f"coinmetrics_{a.upper()}", url, exclude_key_ge=_today_utc(), nan_grace_days=3)
        note(f"coinmetrics_{a.upper()}", url, len(sub), sub.date.min().date(), sub.date.max().date())


def fetch_binanceus_taker(symbol="BTCUSDT"):
    """Binance.US daily klines incl. taker-buy volume (aggressive buyers). binance.com is geo-blocked here."""
    url = "https://api.binance.us/api/v3/klines"
    start, rows = 1500000000000, []
    while True:
        d = get(url, {"symbol": symbol, "interval": "1d", "startTime": start, "limit": 1000}).json()
        if not d:
            break
        rows.extend(d)
        start = d[-1][0] + 86400000
        if len(d) < 1000:
            break
        time.sleep(0.3)
    df = pd.DataFrame(rows, columns=["t", "o", "h", "l", "c", "vol", "ct", "qvol", "n", "taker_buy_base", "taker_buy_quote", "x"])
    df["date"] = pd.to_datetime(df["t"], unit="ms").dt.normalize()
    df = df[df["date"] < pd.Timestamp(datetime.now(timezone.utc).date())]
    out = pd.DataFrame({"date": df["date"], "volume": df["vol"].astype(float),
                        "taker_buy": df["taker_buy_base"].astype(float), "trades": df["n"].astype(int)})
    _save(HIST / f"binanceus_{symbol}.csv", out, f"binanceus_{symbol}", url)
    note(f"binanceus_{symbol}", url, len(out), out.date.min().date(), out.date.max().date())


def fetch_fred(series=("DGS10", "DTB3")):
    for s in series:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}"
        txt = get(url, timeout=120).text
        df = pd.read_csv(io.StringIO(txt))
        df.columns = ["date", s]
        df["date"] = pd.to_datetime(df["date"])
        df[s] = pd.to_numeric(df[s], errors="coerce")
        _save(HIST / f"fred_{s}.csv", df, f"fred_{s}", url)
        note(f"fred_{s}", url, len(df), df.date.min().date(), df.date.max().date())


def main(only=None):
    steps = [("Fear & Greed", fetch_fng),
             ("FRED", fetch_fred),
             ("Coin Metrics", fetch_coinmetrics),
             ("Deribit BTC funding", lambda: fetch_deribit_funding("BTC-PERPETUAL", "BTC")),
             ("Deribit ETH funding", lambda: fetch_deribit_funding("ETH-PERPETUAL", "ETH"))]
    steps += [("Binance.US BTC taker volume", fetch_binanceus_taker)]
    steps += [(f"Coinbase {p}", (lambda p=p: fetch_coinbase(p))) for p in COINBASE_PRODUCTS]
    failures = {}
    if only:
        steps = [x for x in steps if any(o.lower() in x[0].lower() for o in only)]
    for name, fn in steps:
        print(f"[fetch] {name}")
        try:
            fn()
        except Exception as e:  # record, don't fabricate
            failures[name] = repr(e)
            print(f"  FAILED: {e!r}")
    import fcntl
    sp = HIST / "SOURCES.json"
    lockp = HIST / ".sources.lock"
    with open(lockp, "w") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        root = json.loads(sp.read_text()) if sp.exists() else {}
        files = root.get("files", {})
        files.update(SOURCES)
        root["files"] = files
        root["last_failures"] = failures
        tmp = sp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(root, indent=2))
        tmp.replace(sp)
    print("failures:", failures or "none")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
