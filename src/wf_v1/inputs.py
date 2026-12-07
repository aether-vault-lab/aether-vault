"""The only file reader of the walk-forward package. Every read goes through read_pinned(): the path must be on the
allow-list (config.PINS, or a candle file bound by the candle manifest), the bytes are hashed and must equal the pinned
sha256, and nothing under config.FORBIDDEN_PREFIXES is ever opened. Daily and hourly series carry a timeframe tag and
nomix() raises if a computation is handed both (G-NOMIX, test x). Loaders apply the plan's point-in-time rules; the pins
themselves are filter-only copies (DE README WF_V17_INPUTS_README.md)."""
from __future__ import annotations
import csv
import gzip
import hashlib
import io as _io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as K


class PinError(RuntimeError):
    pass


class MixError(RuntimeError):
    """A daily and an hourly series were combined in one computation (G-NOMIX)."""


@dataclass
class Ctx:
    """Where inputs come from. The default is the real repo and config.PINS; tests pass a fixture root and pin table."""
    root: Path = K.ROOT
    pins: dict = field(default_factory=lambda: dict(K.PINS))
    candle_dir: str = K.CANDLE_DIR
    data_end: str = K.DATA_END
    sidecars: dict = field(default_factory=lambda: dict(K.SIDECARS))   # sidecar relpath -> its sha256
    reads: list = field(default_factory=list)          # (relpath, sha256) of every file read, for the run log
    _manifest: dict | None = None
    _excluded: dict | None = None                      # Delta 5: cache of excluded_tickers(ctx)

    def allow_list(self) -> dict:
        """relpath -> sha256 of every readable input (pins with a sha plus every manifest-bound candle file)."""
        out = {p: s for (p, s, _t) in self.pins.values() if s}
        out.update(self.sidecars)
        for t, r in self.candle_manifest().items():
            out[r["pin_file"]] = r["pin_file_sha256"]
        return out

    def candle_manifest(self) -> dict:
        if self._manifest is None:
            b = read_pinned(self, "candle_manifest")
            rows = list(csv.DictReader(_io.StringIO(b.decode())))
            self._manifest = {r["ticker"]: r for r in rows}
        return self._manifest


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _check_path(rel: str):
    r = str(rel)
    if r.startswith("/") or ".." in Path(r).parts:
        raise PinError(f"not a repo-relative path: {rel}")
    for bad in K.FORBIDDEN_PREFIXES:
        if r.startswith(bad):
            raise PinError(f"forbidden input path (live or hourly-store file): {rel}")


def _read(ctx: Ctx, rel: str, want_sha: str) -> bytes:
    _check_path(rel)
    with open(Path(ctx.root) / rel, "rb") as fh:
        b = fh.read()
    got = _sha(b)
    if got != want_sha:
        raise PinError(f"sha mismatch for {rel}: {got[:12]} != pinned {want_sha[:12]}")
    ctx.reads.append((rel, got))
    return b


def read_pinned(ctx: Ctx, name: str) -> bytes:
    if name not in ctx.pins:
        raise PinError(f"{name!r} is not on the allow-list")
    rel, sha, _tf = ctx.pins[name]
    if not sha:
        raise PinError(f"{name!r} is an OPEN PLACEHOLDER (no pinned sha); it may not be read")
    b = _read(ctx, rel, sha)
    sc = rel + ".sha256"
    if sc in ctx.sidecars:                      # cross-check: the pinned sidecar must name the same sha
        if sha not in _read(ctx, sc, ctx.sidecars[sc]).decode():
            raise PinError(f"sidecar {sc} does not name the pinned sha of {rel}")
    return b


def timeframe(name: str, ctx: Ctx | None = None) -> str:
    return (ctx.pins if ctx else K.PINS)[name][2]


def tag(obj, tf: str):
    obj.attrs["timeframe"] = tf
    return obj


def nomix(*objs):
    """Raise MixError if the inputs of one computation mix timeframes (daily with hourly/8h)."""
    tfs = {o.attrs.get("timeframe") for o in objs if hasattr(o, "attrs") and o.attrs.get("timeframe")}
    kinds = {"daily" if t == "daily" else "intraday" for t in tfs if t != "meta"}
    if len(kinds) > 1:
        raise MixError(f"daily and hourly inputs mixed in one computation: {sorted(tfs)}")
    return tfs


def require_tf(obj, tf: str):
    """Raise MixError unless obj is tagged with timeframe tf (daily price voters take daily bars only; E3 hourly only)."""
    got = getattr(obj, "attrs", {}).get("timeframe")
    if got != tf:
        raise MixError(f"expected a {tf} series, got {got!r}")
    return obj


# ------------------------------------------------------------------ candles (plan 4: pinned cs_v02 snapshot, canon hash)
def candle_tickers(ctx: Ctx) -> list:
    """Tickers with a candle pin, minus the tickers excluded by the Delta 5 rule (excluded_tickers)."""
    ex = excluded_tickers(ctx)
    return sorted(t for t in ctx.candle_manifest() if t not in ex)


def load_candles(ctx: Ctx, ticker: str) -> pd.DataFrame:
    """Daily OHLCV from the pinned snapshot file: rows dated <= data_end, de-duplicated by date (first row wins), sorted;
    the canonical sha256 of those raw rows must equal the manifest's canon_sha256_thru_20261128 (test d)."""
    m = ctx.candle_manifest().get(ticker)
    if m is None:
        raise PinError(f"{ticker} is not in the candle manifest")
    if ticker in excluded_tickers(ctx):
        raise PinError(f"{ticker} is an excluded ticker (UNKNOWN listing_date, no real candles; Delta 5): never loaded for trading")
    b = _read(ctx, m["pin_file"], m["pin_file_sha256"])
    rd = csv.reader(_io.StringIO(b.decode()))
    hdr = next(rd)
    if hdr[:6] != ["date", "open", "high", "low", "close", "volume"]:
        raise PinError(f"unexpected candle header in {m['pin_file']}")
    rows = {}
    for x in rd:
        if x and x[0] not in rows:
            rows[x[0]] = x
    keep = [d for d in sorted(rows) if d <= ctx.data_end]
    canon = _sha("\n".join(",".join(rows[d]) for d in keep).encode())
    if canon != m["canon_sha256_thru_20261128"]:
        raise PinError(f"canon sha mismatch for {ticker}")
    df = pd.DataFrame([rows[d][:6] for d in keep], columns=hdr[:6])
    df["date"] = pd.to_datetime(df["date"])
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = df[c].astype(float)
    df = df.set_index("date")
    df.attrs["canon_sha256"] = canon
    return tag(df, "daily")


def candle_canon_text(ctx: Ctx, ticker: str) -> bytes:
    """The canonical byte form of the loaded rows (for test o: byte-identical to the pinned snapshot)."""
    df = load_candles(ctx, ticker)
    m = ctx.candle_manifest()[ticker]
    b = _read(ctx, m["pin_file"], m["pin_file_sha256"])
    rows = {}
    for x in csv.reader(_io.StringIO(b.decode())):
        if x and x[0] != "date" and x[0] not in rows:
            rows[x[0]] = x
    return "\n".join(",".join(rows[d]) for d in sorted(rows) if d <= ctx.data_end).encode(), df


# ------------------------------------------------------------------ daily side inputs
def _csv(ctx: Ctx, name: str, **kw) -> pd.DataFrame:
    b = read_pinned(ctx, name)
    if ctx.pins[name][0].endswith(".gz"):
        b = gzip.decompress(b)
    return pd.read_csv(_io.BytesIO(b), **kw)


def _cut_daily(s, ctx):
    return s[s.index <= pd.Timestamp(ctx.data_end)]


def load_fng(ctx: Ctx) -> pd.Series:
    d = _csv(ctx, "fear_greed", parse_dates=["date"]).drop_duplicates("date").set_index("date").sort_index()["fng"]
    return tag(_cut_daily(d, ctx).astype(float), "daily")


def load_cm_cycle(ctx: Ctx) -> pd.DataFrame:
    d = _csv(ctx, "coinmetrics_BTC_cycle", parse_dates=["date"]).drop_duplicates("date").set_index("date").sort_index()
    return tag(_cut_daily(d, ctx), "daily")


def load_dtb3(ctx: Ctx) -> pd.Series:
    d = _csv(ctx, "dtb3", parse_dates=["date"]).drop_duplicates("date").set_index("date").sort_index()["DTB3"]
    d = pd.to_numeric(d, errors="coerce").dropna()
    return tag(_cut_daily(d, ctx), "daily")


def load_deribit_funding(ctx: Ctx) -> pd.Series:
    """funding_1d for UTC day D, usable at the close of D; partial days (< 20 h) dropped (plan 4)."""
    d = _csv(ctx, "funding_deribit_daily", parse_dates=["date"]).drop_duplicates("date").set_index("date").sort_index()
    d = d[pd.to_numeric(d["hours"], errors="coerce") >= K.FUNDING_MIN_HOURS]
    return tag(_cut_daily(d["funding_1d"].astype(float), ctx), "daily")


def load_v5_schedule(ctx: Ctx) -> list:
    """Rows of the pinned v5 schedule for seed 42, variant cycle_only (AMBIGUITY A-5, flagged): [(trade_year, params)]."""
    S = _csv(ctx, "v5_schedule")
    S = S[(S["seed"] == 42) & S["variant"].astype(str).str.startswith("cycle_only")]
    meta = {"seed", "variant", "trade_year", "fit"}
    out = []
    for _, r in S.sort_values("trade_year").iterrows():
        p = {k: r[k] for k in S.columns if k not in meta}
        p["smooth"] = int(p["smooth"])
        out.append((int(r["trade_year"]), p))
    return out


# ------------------------------------------------------------------ as-of interval dates (Delta 5: defined handling)
# Every date column of universe_asof_intervals.csv, and what the wf_v1 code does with it:
#   listing_date, delist_last_real_candle_date : PARSED (d3_pure.universe_from_asof, secondary.Secondary) through interval_dates().
#       blank / NA = no value (delist: not delisted; listing: PinError). UNKNOWN or any non-ISO value = PinError; nothing is coerced.
#   last_real_candle_thru_20261128, successor_effective_date : never parsed by any wf_v1/d3v5/guards path; still checked here
#       (ISO date or blank/NA; UNKNOWN or junk on a non-excluded ticker = PinError).
#   listing_announcement_date, delist_announcement_date : never parsed; UNKNOWN is their documented value (all 478 / 86 rows);
#       only ISO date, blank/NA or UNKNOWN is accepted.
# The one exception is the exclusion rule below: a ticker with an UNKNOWN listing_date AND zero real candles is removed.
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PARSED_DATE_COLS = ("listing_date", "delist_last_real_candle_date")
STRICT_UNPARSED_DATE_COLS = ("last_real_candle_thru_20261128", "successor_effective_date")
UNKNOWN_OK_DATE_COLS = ("listing_announcement_date", "delist_announcement_date")


def _cell(v):
    """str, or None for NaN / None / '' / 'NA'."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    s = str(v).strip()
    return None if s in ("", "NA") else s


def parse_asof_date(v, col: str, ticker: str):
    """Timestamp, or None for a blank / NA cell. UNKNOWN, a non-ISO string, or an impossible date raises PinError."""
    s = _cell(v)
    if s is None:
        return None
    if not ISO_DAY.match(s):
        raise PinError(f"as-of intervals: {ticker}: {col}={s!r} is UNKNOWN or not an ISO date")
    try:
        return pd.Timestamp(s)
    except (ValueError, TypeError) as e:
        raise PinError(f"as-of intervals: {ticker}: {col}={s!r} is not a valid date ({e})")


def interval_dates(I: pd.DataFrame) -> dict:
    """{ticker: (listing Timestamp or None, last-real-candle Timestamp or None)} with the handling above. A column that is
    absent from the frame (the fixtures carry three columns) is skipped; a present listing_date may not be blank."""
    out = {}
    cols = set(I.columns)
    for _, r in I.iterrows():
        t = str(r["ticker"])
        lo = hi = None
        if "listing_date" in cols:
            lo = parse_asof_date(r["listing_date"], "listing_date", t)
            if lo is None:
                raise PinError(f"as-of intervals: {t}: listing_date is blank")
        if "delist_last_real_candle_date" in cols:
            hi = parse_asof_date(r["delist_last_real_candle_date"], "delist_last_real_candle_date", t)
        for c in STRICT_UNPARSED_DATE_COLS:
            if c in cols:
                parse_asof_date(r[c], c, t)
        for c in UNKNOWN_OK_DATE_COLS:
            if c in cols:
                s = _cell(r[c])
                if s is not None and s.upper() != "UNKNOWN":
                    parse_asof_date(s, c, t)
        out[t] = (lo, hi)
    return out


def candle_real_days(ctx: Ctx, ticker: str) -> int:
    """Rows with volume > 0 dated <= data_end in the PINNED candle file itself (read through the sha-checked reader; first
    row per date wins, as in load_candles). This is the assertion of the exclusion rule, not the CSV or manifest count."""
    m = ctx.candle_manifest()[ticker]
    b = _read(ctx, m["pin_file"], m["pin_file_sha256"])
    rd = csv.reader(_io.StringIO(b.decode()))
    hdr = next(rd)
    if hdr[:6] != ["date", "open", "high", "low", "close", "volume"]:
        raise PinError(f"unexpected candle header in {m['pin_file']}")
    seen, real = set(), 0
    for x in rd:
        if x and x[0] not in seen:
            seen.add(x[0])
            if x[0] <= ctx.data_end and float(x[5]) > 0:
                real += 1
    return real


def excluded_tickers(ctx: Ctx) -> dict:
    """{ticker: evidence} of the tickers that are never tradable (Auditor ruling, Delta 5): listing_date is UNKNOWN AND the
    interval's real_candle_days_thru_20261128 is 0 AND the candle manifest's count is 0 AND the pinned candle file has zero
    real (volume > 0) candles. A ticker with an UNKNOWN listing_date but any real candle (or a count that disagrees with the
    file) raises PinError. Cached on the ctx; empty when the ctx has no as-of intervals pin (fixtures built without one)."""
    if ctx._excluded is not None:
        return ctx._excluded
    ex = {}
    if "universe_asof_intervals" in ctx.pins and ctx.pins["universe_asof_intervals"][1]:
        I = _csv(ctx, "universe_asof_intervals")
        for _, r in I.iterrows():
            t = str(r["ticker"])
            lst = _cell(r["listing_date"]) if "listing_date" in I.columns else None
            if lst is None or lst.upper() != "UNKNOWN":
                continue
            man = ctx.candle_manifest()                       # read only when an UNKNOWN listing needs the zero-candle assertion
            if t not in man:
                raise PinError(f"{t}: listing_date UNKNOWN and no candle pin to assert zero real candles against")
            n_int = _cell(r["real_candle_days_thru_20261128"]) if "real_candle_days_thru_20261128" in I.columns else None
            n_man = man[t].get("real_candle_days_thru_20261128")
            n_file = candle_real_days(ctx, t)
            if n_file != 0 or n_int is None or int(float(n_int)) != 0 or n_man is None or int(n_man) != 0:
                raise PinError(f"{t}: listing_date UNKNOWN on a ticker with real candles or inconsistent counts "
                               f"(file {n_file}, intervals {n_int}, manifest {n_man})")
            ex[t] = {"ticker": t, "rule": "listing_date UNKNOWN and real_candle_days 0 and zero real candles in the pinned candle file",
                     "listing_date": "UNKNOWN", "intervals_real_candle_days": 0, "manifest_real_candle_days": 0,
                     "candle_file_real_days": n_file, "candle_file": man[t]["pin_file"], "candle_file_sha256": man[t]["pin_file_sha256"],
                     "status_2026_11_29": _cell(r["status_2026_11_29"]) if "status_2026_11_29" in I.columns else None,
                     "delist_last_real_candle_date": _cell(r["delist_last_real_candle_date"]) if "delist_last_real_candle_date" in I.columns else None}
    ctx._excluded = ex
    return ex


def load_universe_asof(ctx: Ctx):
    """(daily membership {date: set(members_eligible_200)}, intervals frame). Point-in-time from the as-of pins only.
    Excluded tickers (excluded_tickers) are removed from every day's membership and from the intervals frame, and the
    removal is recorded: ctx._excluded[t]['asof_daily_member_days_removed'] (0 when the daily pin never lists it).
    Every date column of the remaining rows is checked (interval_dates): UNKNOWN or non-ISO values raise PinError."""
    D = _csv(ctx, "universe_asof_daily", parse_dates=["date"])
    D = D[D["date"] <= pd.Timestamp(ctx.data_end)]
    ex = excluded_tickers(ctx)
    mem, removed = {}, {t: 0 for t in ex}
    for d, m in zip(D["date"], D["members_eligible_200"]):
        s = set(str(m).split()) if isinstance(m, str) else set()
        for t in ex:
            if t in s:
                s.discard(t); removed[t] += 1
        mem[pd.Timestamp(d)] = s
    for t in ex:
        ex[t]["asof_daily_member_days_removed"] = removed[t]
    I = _csv(ctx, "universe_asof_intervals")
    I = I[~I["ticker"].astype(str).isin(ex)].reset_index(drop=True)
    interval_dates(I)
    return mem, I


def load_fill_session_pin(ctx: Ctx) -> dict:
    import json
    return json.loads(read_pinned(ctx, "fill_session_pin").decode())


# ------------------------------------------------------------------ intraday / indicator inputs (DE pins)
def _parquet(ctx: Ctx, name: str) -> pd.DataFrame:
    return pd.read_parquet(_io.BytesIO(read_pinned(ctx, name)))


def _late_filled_usable(df: pd.DataFrame, nominal: pd.Series) -> pd.Series:
    """AMBIGUITY A-6 (flagged): a row flagged late_filled is usable only from max(nominal availability, fetched_at)."""
    use = nominal.copy()
    if "late_filled" in df.columns and "fetched_at" in df.columns:
        lf = df["late_filled"].fillna(False).astype(bool).to_numpy()
        if lf.any():
            fa = pd.to_datetime(df["fetched_at"], utc=True)
            use = pd.Series(np.where(lf, np.maximum(use.to_numpy(), fa.to_numpy()), use.to_numpy()), index=use.index)
    return use


def load_hourly_close(ctx: Ctx, name: str) -> pd.DataFrame:
    """Hourly bars (ts = bar open, UTC). Cut at < data_end + 1 day. Columns: close, usable_at = ts + 1 h (bar close)."""
    d = _parquet(ctx, name)
    ts = pd.to_datetime(d["ts"], utc=True)
    d = d.assign(ts=ts).drop_duplicates("ts").sort_values("ts")
    d = d[d["ts"] < pd.Timestamp(ctx.data_end, tz="UTC") + pd.Timedelta(days=1)]
    out = pd.DataFrame({"close": d["close"].astype(float).to_numpy()}, index=pd.DatetimeIndex(d["ts"]))
    return tag(out, "hourly")


def load_binance_funding(ctx: Ctx) -> pd.DataFrame:
    d = _parquet(ctx, "funding_binance")
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    d = d.drop_duplicates("ts_utc").sort_values("ts_utc")
    d = d[d["ts_utc"] < pd.Timestamp(ctx.data_end, tz="UTC") + pd.Timedelta(days=1)]
    d["usable_at"] = _late_filled_usable(d, d["ts_utc"]).to_numpy()
    return tag(d.reset_index(drop=True), "8h")


def load_binance_oi(ctx: Ctx) -> pd.DataFrame:
    d = _parquet(ctx, "binance_metrics")
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    d = d.drop_duplicates("ts_utc").sort_values("ts_utc")
    d = d[d["ts_utc"] < pd.Timestamp(ctx.data_end, tz="UTC") + pd.Timedelta(days=1)]
    d["usable_at"] = _late_filled_usable(d, d["ts_utc"]).to_numpy()
    return tag(d[["ts_utc", "sum_open_interest", "usable_at"]].reset_index(drop=True), "hourly")


def load_kraken_liq(ctx: Ctx) -> pd.DataFrame:
    d = _parquet(ctx, "kraken_liq")
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    d = d.drop_duplicates("ts_utc").sort_values("ts_utc")
    d = d[d["ts_utc"] < pd.Timestamp(ctx.data_end, tz="UTC") + pd.Timedelta(days=1)]
    d["usable_at"] = _late_filled_usable(d, d["ts_utc"]).to_numpy()
    return tag(d[["ts_utc", "value", "usable_at"]].reset_index(drop=True), "daily")


def load_stablecoin(ctx: Ctx) -> pd.Series:
    """Report-only C4 input: daily total supply, 2-day lag applied by the caller. Current-vintage, revisable."""
    d = _parquet(ctx, "stablecoin")
    d["ts_utc"] = pd.to_datetime(d["ts_utc"], utc=True)
    d = d.drop_duplicates("ts_utc").sort_values("ts_utc")
    s = pd.Series(d["circulating_usd"].astype(float).to_numpy(), index=d["ts_utc"].dt.tz_localize(None).dt.normalize())
    return tag(_cut_daily(s, ctx), "daily")


# ------------------------------------------------------------------ as-of verifiability (test n)
VERIFIABLE_FROM = pd.Timestamp("2026-11-27")


def asof_status(dates) -> np.ndarray:
    """Inputs dated before 2026-11-27 have only a download-time available_at: UNVERIFIABLE, never 'passing'."""
    d = pd.DatetimeIndex(pd.to_datetime(dates)).tz_localize(None) if getattr(pd.DatetimeIndex(pd.to_datetime(dates)), "tz", None) else pd.DatetimeIndex(pd.to_datetime(dates))
    return np.where(d < VERIFIABLE_FROM, "UNVERIFIABLE", "VERIFIABLE")


# ------------------------------------------------------------------ the ten DE pins against the two DE manifests
def verify_pin_manifests(ctx: Ctx) -> dict:
    """Every DE pin named in config.MANIFEST_PINS must appear in its DE manifest (PIN_MANIFEST_wf_v17_inputs.csv for the
    original six, PIN_MANIFEST_wf_v17_inputs_addendum_1.csv for the four USDT legs and the gap list) with the same path
    and sha256 as the allow-list. Returns {pin name: manifest data_rows}."""
    out = {}
    for man, names in K.MANIFEST_PINS.items():
        rows = {r["path"]: r for r in csv.DictReader(_io.StringIO(read_pinned(ctx, man).decode()))}
        for n in names:
            rel, sha, _tf = ctx.pins[n]
            r = rows.get(rel)
            if r is None or r["sha256"] != sha:
                raise PinError(f"{n} ({rel}) does not match {man}")
            out[n] = int(r["data_rows"])
    return out
