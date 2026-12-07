"""v5 data: full Coinbase USD universe (online AND delisted, to reduce survivorship bias),
Binance.US early history for the same coins, and extra free Coin Metrics BTC cycle metrics.
Usage: python3 src/fetch_v5.py [coinbase|binanceus|cm|coinbase-update|binanceus-update]

coinbase / binanceus: full historic fetch, skips files that already exist (coinbase_one will not overwrite an existing CSV).
coinbase-update / binanceus-update: append missing complete UTC days for currently
online/listed products only. Delisted coins are left untouched. No interpolation.
cm: always re-downloads coinmetrics_BTC_cycle.csv.
"""
from __future__ import annotations
import json, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import append_only
from fetch_data import get, HIST, _save

VERSION = "1.1"  # 2026-12-06: coinbase_one never overwrites; _append_rows always merge_daily_csv

UNIV = HIST / "universe"
UNIV.mkdir(exist_ok=True)
STABLE = {"USDT", "USDC", "DAI", "BUSD", "GUSD", "PAX", "PYUSD", "UST", "MUSD", "EURC", "GYEN", "RAI",
          "WBTC", "CBETH", "WLUNA", "USD", "TUSD", "PAXG", "LSETH", "EUROC", "FDUSD", "RLUSD", "USDS", "USD1", "WAMPL"}
_lock = threading.Lock()
_last = [0.0]


def throttled_get(url, params, min_gap=0.12):
    with _lock:
        wait = _last[0] + min_gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
    return get(url, params)


def coinbase_one(prod):
    pid, base = prod["id"], prod["base_currency"]
    out = UNIV / f"cb_{base}.csv"
    if out.exists():
        return base, "cached"
    url = f"https://api.exchange.coinbase.com/products/{pid}/candles"
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    rows, empty, cur = [], 0, end
    while cur.year >= 2015:
        start = cur - timedelta(days=300)
        try:
            d = throttled_get(url, {"granularity": 86400, "start": start.isoformat(), "end": cur.isoformat()}).json()
        except Exception as e:
            return base, f"error {e!r}"
        if isinstance(d, list) and d:
            rows.extend(d); empty = 0
        else:
            empty += 1
            if empty >= 3 and rows:  # walked past the listing date
                break
            if empty >= 5:  # nothing at all in last ~4 years -> long-dead / never traded
                break
        cur = start
    if not rows:
        return base, "no data"
    df = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
    df["date"] = pd.to_datetime(df["time"], unit="s").dt.normalize()
    df = df.drop(columns="time").drop_duplicates("date").sort_values("date")
    df = df[df["date"] < pd.Timestamp(end.date())][["date", "open", "high", "low", "close", "volume"]]
    S = _write_universe_first_seen(out, df, "coinbase_universe_backfill")
    if S.get("refused"):
        return base, "refused overwrite (existing file)"
    if S.get("error"):
        return base, f"error {S['error']}"
    return base, f"{len(df)} rows {df.date.min().date()}..{df.date.max().date()} status={prod['status']}"


def fetch_coinbase_universe():
    prods = get("https://api.exchange.coinbase.com/products").json()
    usd = [p for p in prods if p["quote_currency"] == "USD" and p["base_currency"] not in STABLE]
    (UNIV / "coinbase_products.json").write_text(json.dumps(
        [{k: p[k] for k in ("id", "base_currency", "status")} for p in usd], indent=0))
    print(f"{len(usd)} Coinbase USD products (non-stable), {sum(p['status']=='delisted' for p in usd)} delisted")
    log = {}
    with ThreadPoolExecutor(4) as ex:
        for base, msg in ex.map(coinbase_one, usd):
            log[base] = msg
            print(f"  {base}: {msg}", flush=True)
    (UNIV / "coinbase_fetch_log.json").write_text(json.dumps(log, indent=0))


def fetch_binanceus_universe():
    info = get("https://api.binance.us/api/v3/exchangeInfo").json()
    cb = {p["base_currency"] for p in json.loads((UNIV / "coinbase_products.json").read_text())}
    syms = {}
    for s in info["symbols"]:
        b, q = s["baseAsset"], s["quoteAsset"]
        if b in cb and q in ("USD", "USDT") and (b not in syms or q == "USD"):
            syms[b] = s["symbol"]
    print(f"{len(syms)} Binance.US pairs overlap Coinbase universe")
    for b, sym in sorted(syms.items()):
        out = UNIV / f"bus_{b}.csv"
        if out.exists():
            continue
        start, rows = 1500000000000, []
        while True:
            d = get("https://api.binance.us/api/v3/klines", {"symbol": sym, "interval": "1d", "startTime": start, "limit": 1000}).json()
            if not isinstance(d, list) or not d:
                break
            rows.extend(d); start = d[-1][0] + 86400000
            if len(d) < 1000:
                break
            time.sleep(0.25)
        if not rows:
            continue
        df = pd.DataFrame(rows).iloc[:, :6]
        df.columns = ["t", "open", "high", "low", "close", "volume"]
        df["date"] = pd.to_datetime(df["t"], unit="ms").dt.normalize()
        df = df[df["date"] < pd.Timestamp(datetime.now(timezone.utc).date())]
        df = df[["date", "open", "high", "low", "close", "volume"]].astype({c: float for c in ["open", "high", "low", "close", "volume"]})
        df = df[df["volume"] > 0]
        df.to_csv(out, index=False)
        print(f"  {b} ({sym}): {len(df)} rows {df.date.min().date()}..{df.date.max().date()}", flush=True)
        time.sleep(0.25)


def fetch_cm_cycle():
    url = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
    metrics = ["PriceUSD", "CapMrktCurUSD", "CapMVRVCur", "SplyCur", "IssTotUSD", "FeeTotNtv", "HashRate"]
    params = {"assets": "btc", "metrics": ",".join(metrics), "frequency": "1d", "page_size": 10000, "paging_from": "start"}
    r = get(url, params).json(); out = list(r["data"])
    while r.get("next_page_url"):
        r = get(r["next_page_url"]).json(); out.extend(r["data"])
    df = pd.DataFrame(out)
    df["date"] = pd.to_datetime(df["time"].str[:10])
    df = df[["date"] + metrics]
    for m in metrics:
        df[m] = pd.to_numeric(df[m], errors="coerce")
    _save(HIST / "coinmetrics_BTC_cycle.csv", df, "coinmetrics_BTC_cycle", url,
          exclude_key_ge=datetime.now(timezone.utc).strftime("%Y-%m-%d"), nan_grace_days=3)
    print(f"  cm cycle: {len(df)} rows {df.date.min().date()}..{df.date.max().date()}")


def _naive_day(s):
    s = pd.to_datetime(s)
    if getattr(s.dt, "tz", None) is not None:
        s = s.dt.tz_convert("UTC").dt.tz_localize(None)
    return s.dt.normalize()


def _write_daily_csv(path, df):
    out = df.copy()
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    out.to_csv(path, index=False)


def _write_universe_first_seen(path, df, source):
    """Fail closed: never overwrite an existing universe CSV. A first write uses merge_daily_csv."""
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        print(f"  REFUSED overwrite of existing {path.name} (first-seen gate)", flush=True)
        return {"refused": True, "error": None, "file": str(path)}
    S = append_only.merge_daily_csv(path, df, source=source, url="")
    if S.get("error"):
        print("  " + append_only.summary_line(S), flush=True)
    return S


def _append_rows(out, add, source):
    """Append new complete days to a universe csv. Always merge_daily_csv: a key already in the file is
    never written twice (identical row skipped; a differing row is logged to history/revisions/, not
    written). The flag-off raw append (`to_csv(..., mode='a')`) is retired because it could duplicate
    keys. If flag `dedup` is missing, still merge and print a warning.
    """
    if not append_only.enabled("dedup", out):
        print("  WARNING: append_only flag `dedup` is off; refusing raw append, using merge_daily_csv anyway", flush=True)
    S = append_only.merge_daily_csv(out, add, source=source, url="")
    if S["error"] or S["revised_cells"] or S["interior_late_fill_rows"] or S["identical"]:
        print("  " + append_only.summary_line(S), flush=True)
    return S


def update_coinbase_universe():
    """Append new complete UTC days for currently online non-stable Coinbase USD markets."""
    prods = get("https://api.exchange.coinbase.com/products").json()
    usd = [p for p in prods if p["quote_currency"] == "USD" and p["base_currency"] not in STABLE]
    (UNIV / "coinbase_products.json").write_text(json.dumps(
        [{k: p[k] for k in ("id", "base_currency", "status")} for p in usd], indent=0))
    online = [p for p in usd if p.get("status") != "delisted"]
    print(f"{len(usd)} Coinbase USD products (non-stable), {len(usd)-len(online)} delisted, "
          f"{len(online)} online to update")
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    cutoff = pd.Timestamp(end.date())
    log = {}

    def one(prod):
        try:
            return _coinbase_append_one(prod, end, cutoff)
        except Exception as e:
            return prod["base_currency"], f"error {e!r}"

    def _coinbase_append_one(prod, end, cutoff):
        pid, base = prod["id"], prod["base_currency"]
        out = UNIV / f"cb_{base}.csv"
        if not out.exists():
            return coinbase_one(prod)
        existing = pd.read_csv(out)
        existing["date"] = _naive_day(existing["date"])
        last = existing["date"].max()
        if pd.isna(last):
            start = datetime(2015, 1, 1)
            last = pd.Timestamp("1677-01-01")  # sentinel so all fetched days are "new"
        elif last >= cutoff - pd.Timedelta(days=1):
            return base, f"up to date last={last.date()}"
        else:
            start = (last + pd.Timedelta(days=1)).to_pydatetime()
            if getattr(start, "tzinfo", None) is not None:
                start = start.replace(tzinfo=None)
        # walk forward in 300-day chunks from start to end (both naive UTC)
        rows, cur = [], start
        while cur < end:
            chunk_end = min(cur + timedelta(days=300), end)
            try:
                d = throttled_get(f"https://api.exchange.coinbase.com/products/{pid}/candles",
                                  {"granularity": 86400,
                                   "start": cur.replace(tzinfo=timezone.utc).isoformat(),
                                   "end": chunk_end.replace(tzinfo=timezone.utc).isoformat()}).json()
            except Exception as e:
                return base, f"error {e!r}"
            if isinstance(d, list) and d:
                rows.extend(d)
            cur = chunk_end
        if not rows:
            return base, f"no new rows last={last.date()}"
        df = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
        df["date"] = pd.to_datetime(df["time"], unit="s").dt.normalize()
        df = df.drop(columns="time").drop_duplicates("date").sort_values("date")
        df = df[(df["date"] > last) & (df["date"] < cutoff)][["date", "open", "high", "low", "close", "volume"]]
        if df.empty:
            return base, f"no new rows last={last.date()}"
        # Append only — do not rewrite historical rows (avoids float reformatting).
        add = df.copy()
        add["date"] = pd.to_datetime(add["date"]).dt.strftime("%Y-%m-%d")
        _append_rows(out, add, "coinbase_universe_update")
        was = "empty" if last.year < 1700 else str(last.date())
        return base, f"+{len(df)} rows {df.date.min().date()}..{df.date.max().date()} (was {was})"

    with ThreadPoolExecutor(4) as ex:
        for base, msg in ex.map(one, online):
            log[base] = msg
            print(f"  {base}: {msg}", flush=True)
    (UNIV / "coinbase_fetch_log.json").write_text(json.dumps(log, indent=0))


def update_binanceus_universe():
    """Append new complete UTC days for Binance.US pairs that still exist and overlap Coinbase."""
    info = get("https://api.binance.us/api/v3/exchangeInfo").json()
    cb = {p["base_currency"] for p in json.loads((UNIV / "coinbase_products.json").read_text())
          if p.get("status") != "delisted"}
    syms = {}
    for s in info["symbols"]:
        if s.get("status") not in (None, "TRADING"):
            # skip explicitly halted/break symbols; still allow missing status
            if s.get("status") != "TRADING":
                continue
        b, q = s["baseAsset"], s["quoteAsset"]
        if b in cb and q in ("USD", "USDT") and (b not in syms or q == "USD"):
            syms[b] = s["symbol"]
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    cutoff = pd.Timestamp(end.date())
    print(f"{len(syms)} currently-listed Binance.US pairs overlap live Coinbase universe")
    for b, sym in sorted(syms.items()):
        out = UNIV / f"bus_{b}.csv"
        start_ms = 1500000000000
        existing = None
        last = None
        if out.exists():
            existing = pd.read_csv(out)
            existing["date"] = _naive_day(existing["date"])
            last = existing["date"].max()
            if not pd.isna(last) and last >= cutoff - pd.Timedelta(days=1):
                print(f"  {b} ({sym}): up to date last={last.date()}", flush=True)
                continue
            if not pd.isna(last):
                start_ms = int((last + pd.Timedelta(days=1)).timestamp() * 1000)
        rows = []
        start = start_ms
        while True:
            d = get("https://api.binance.us/api/v3/klines",
                    {"symbol": sym, "interval": "1d", "startTime": start, "limit": 1000}).json()
            if not isinstance(d, list) or not d:
                break
            rows.extend(d)
            start = d[-1][0] + 86400000
            if len(d) < 1000:
                break
            time.sleep(0.25)
        if not rows:
            print(f"  {b} ({sym}): no new rows" + (f" last={last.date()}" if last is not None else ""), flush=True)
            time.sleep(0.15)
            continue
        df = pd.DataFrame(rows).iloc[:, :6]
        df.columns = ["t", "open", "high", "low", "close", "volume"]
        df["date"] = pd.to_datetime(df["t"], unit="ms").dt.normalize()
        df = df[df["date"] < cutoff]
        df = df[["date", "open", "high", "low", "close", "volume"]].astype(
            {c: float for c in ["open", "high", "low", "close", "volume"]})
        df = df[df["volume"] > 0]
        if existing is not None and last is not None:
            df = df[df["date"] > last]
            if df.empty:
                print(f"  {b} ({sym}): no new rows last={last.date()}", flush=True)
                time.sleep(0.15)
                continue
            add = df.copy()
            add["date"] = pd.to_datetime(add["date"]).dt.strftime("%Y-%m-%d")
            _append_rows(out, add, "binanceus_universe_update")
        else:
            _write_daily_csv(out, df.drop_duplicates("date").sort_values("date"))
        print(f"  {b} ({sym}): +{len(df)} rows {df.date.min().date()}..{df.date.max().date()}", flush=True)
        time.sleep(0.25)


if __name__ == "__main__":
    which = sys.argv[1:] or ["cm", "coinbase-update", "binanceus-update"]
    if "cm" in which: fetch_cm_cycle()
    if "coinbase" in which: fetch_coinbase_universe()
    if "coinbase-update" in which: update_coinbase_universe()
    if "binanceus" in which: fetch_binanceus_universe()
    if "binanceus-update" in which: update_binanceus_universe()
