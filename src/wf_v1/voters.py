"""Daily voter states, the macro gate, the B3 co-sign and the ETH/SOL ratio states on the UTC daily calendar (plan 4-5).
Each array value at day index t uses only data available at the close of t under the plan's lag rules. Daily price
voters read only the pinned daily candles; E3 reads only its hourly feeds (never a daily close; G-NOMIX)."""
from __future__ import annotations
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as K
from . import inputs as IO
from . import pure_blocks as PB
from . import pure_e3 as PE
from . import pure_trend as PT
from . import pure_v5 as P5

ALL_VOTERS = ("TT", "E3", "SMA10", "H26b", "V5T", "V5B", "H26c", "PS", "W20")


class AthPriorError(ValueError):
    pass


def daily_features(D: pd.DataFrame, **kw) -> pd.DataFrame:
    """Replay-path feature call (test e): ath_prior is refused."""
    if "ath_prior" in kw:
        raise AthPriorError("ath_prior is forbidden on the replay path")
    IO.nomix(D)
    return PB.daily_mode_features(D)


def calendar(start=K.DATA_START, end=K.DATA_END) -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq="D")


def real_only(D: pd.DataFrame) -> pd.DataFrame:
    return D[D["volume"].fillna(0) > 0]


def on_cal(s: pd.Series, cal) -> np.ndarray:
    return s.reindex(cal).to_numpy(float)


# ------------------------------------------------------------------ price voters on BTC daily (pinned candles)
def weekly_last(close_real: pd.Series) -> pd.Series:
    """Completed W-SUN weekly closes (the Sunday daily close)."""
    return close_real.resample("W-SUN").last().dropna()


def _weekly_state_on_cal(wk_flag: pd.Series, cal) -> np.ndarray:
    """State of the latest completed week (week end <= t) on each day t."""
    s = wk_flag.astype(float).reindex(cal.union(wk_flag.index)).ffill().reindex(cal)
    return np.nan_to_num(s.to_numpy(float), nan=0.0) > 0


def tt_vote(btc: pd.DataFrame, cal) -> np.ndarray:
    IO.require_tf(btc, "daily")
    close = on_cal(btc["close"].where(btc["volume"] > 0), cal)
    _up, dn = PT.weekly_cross(close, cal, PT.TT_SMA_W)
    return PT.persist(dn, PT.TT_PERSIST, 0) & PT.ath_within(close, PT.TT_ATH_DAYS)


def running_ath(close: np.ndarray) -> np.ndarray:
    c = pd.Series(close).ffill().to_numpy(float)
    return np.fmax.accumulate(np.nan_to_num(c, nan=-np.inf))


def sma10_vote(btc: pd.DataFrame, cal, dd=0.25) -> np.ndarray:
    """Weekly close below the 10-week SMA (latest completed week), ATH within 365 d, close >= 25% below ATH."""
    IO.require_tf(btc, "daily")
    r = real_only(btc)["close"]
    wk = weekly_last(r)
    below = (wk < wk.rolling(10, min_periods=10).mean()).where(wk.rolling(10, min_periods=10).mean().notna(), False)
    wstate = _weekly_state_on_cal(below, cal)
    close = on_cal(r, cal)
    ath = running_ath(close)
    with np.errstate(invalid="ignore"):
        deep = np.isfinite(close) & (close <= (1.0 - dd) * ath)
    return wstate & PT.ath_within(close, 365) & deep


def w20_vote(btc: pd.DataFrame, cal) -> np.ndarray:
    """The last two completed weekly closes above SMA20 (each against its own week's SMA20)."""
    IO.require_tf(btc, "daily")
    wk = weekly_last(real_only(btc)["close"])
    sma = wk.rolling(20, min_periods=20).mean()
    above = (wk > sma) & sma.notna()
    two = above & above.shift(1, fill_value=False)
    return _weekly_state_on_cal(two, cal)


def ps_vote(btc: pd.DataFrame, cal) -> np.ndarray:
    """Price structure: c1 or c2 of the frozen score_frame copy on BTC daily real candles."""
    IO.require_tf(btc, "daily")
    F = PB.score_frame(btc, None)
    v = (F["c1"].astype(bool) | F["c2"].astype(bool)).astype(float)
    return np.nan_to_num(v.reindex(cal).to_numpy(float), nan=0.0) > 0


# ------------------------------------------------------------------ v5 voters
def v5_votes(cm_cycle: pd.DataFrame, fng: pd.Series, funding_d: pd.Series, schedule: list, cal):
    """V5T: TopScore >= top_th; V5B: BottomScore >= bot_th, with the schedule row of trade year Y used only in Y
    (pinned results/v5/walkforward_schedules.csv, seed 42, cycle_only). Before the first row: not agreeing."""
    IO.nomix(cm_cycle, fng, funding_d)
    ext = pd.DataFrame(index=cal)
    ext["fng"] = P5._avail(fng, P5.V5_LAGS["fng"], cal, None, ffill_limit=3)
    ext["funding_btc"] = P5._avail(funding_d, P5.V5_LAGS["funding"], cal, None, ffill_limit=3)
    sig = P5.cycle_signals(cm_cycle, ext, cal)
    Tm = P5.ramps(sig, P5.TOP_RAMPS)[P5.TOP_KEYS].to_numpy(float)
    Bm = P5.ramps(sig, P5.BOTTOM_RAMPS)[P5.BOT_KEYS].to_numpy(float)
    vt = np.zeros(len(cal), bool); vb = np.zeros(len(cal), bool)
    yrs = cal.year.to_numpy()
    for yr, p in schedule:
        wt = np.array([p[f"wt_{k}"] for k in P5.TOP_KEYS], float); wb = np.array([p[f"wb_{k}"] for k in P5.BOT_KEYS], float)
        T = P5._wmean(Tm, wt); B = P5._wmean(Bm, wb)
        if p["smooth"] > 1:
            T = pd.Series(T).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
            B = pd.Series(B).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
        m = yrs == yr
        vt[m] = T[m] >= p["top_th"]; vb[m] = B[m] >= p["bot_th"]
    return vt, vb


# ------------------------------------------------------------------ H-026 (spec v1.0, sha 612a2191...)
def _usable_for_lag(df: pd.DataFrame, lag_days: int) -> pd.DataFrame:
    """Rows dated d serve the decision at the close of d + lag (time d + lag + 1 day UTC). A row whose usable_at
    (late_filled rule, A-6) is later than that decision time is dropped. Adds column d (UTC date, naive)."""
    out = df.copy()
    out["d"] = out["ts_utc"].dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize()
    if "usable_at" in out.columns:
        dec = (out["d"] + pd.Timedelta(days=lag_days + 1)).dt.tz_localize("UTC")
        ua = pd.to_datetime(out["usable_at"], utc=True)
        out = out[ua.isna() | (ua <= dec)]
    return out


def funding_f7(fund: pd.DataFrame, cal, lag_days=None):
    """F7 at the as-of date D - lag: sum of the 7 daily sums S(d), each exactly 3 prints (00/08/16 UTC). Also returns
    the latest print time each decision could use (availability test)."""
    lag_days = K.FUNDING_LAG_DAYS if lag_days is None else lag_days
    IO.nomix(fund)
    f = _usable_for_lag(fund, lag_days)
    g = f.groupby("d")["funding_rate"]
    S = g.sum().where(g.count() == 3)
    S = S.reindex(pd.date_range(S.index.min(), max(S.index.max(), cal[-1]), freq="D")) if len(S) else S
    F7 = S.rolling(7, min_periods=7).sum()
    asof = cal - pd.Timedelta(days=lag_days)
    vals = F7.reindex(asof).to_numpy(float)
    last_ts = f.groupby("d")["ts_utc"].max().reindex(asof)
    return vals, last_ts.to_numpy()


def oi_drop(oi: pd.DataFrame, cal, delta=0.10, lag_days=None):
    """OI(d) = last non-zero hourly sum_open_interest on UTC date d (zero = missing); running high over defined days;
    drop at D - lag: OI <= (1 - delta) * H_OI. Missing -> NaN."""
    lag_days = K.OI_LAG_DAYS if lag_days is None else lag_days
    IO.nomix(oi)
    o = _usable_for_lag(oi[oi["sum_open_interest"].fillna(0) > 0], lag_days)
    last = o.sort_values("ts_utc").groupby("d").tail(1).set_index("d")
    OI = last["sum_open_interest"].astype(float)
    H = OI.cummax()
    asof = cal - pd.Timedelta(days=lag_days)
    oi_a, h_a = OI.reindex(asof).to_numpy(float), H.reindex(asof).ffill().to_numpy(float)
    # running high must use only days <= as-of date: H.reindex(asof) is H at that date (cummax); ffill only fills
    # days whose own OI is missing, and the vote is missing on those days anyway (oi_a NaN).
    with np.errstate(invalid="ignore"):
        drop = np.where(np.isfinite(oi_a) & np.isfinite(h_a), (oi_a <= (1.0 - delta) * h_a).astype(float), np.nan)
    return drop, last["ts_utc"].reindex(asof).to_numpy()


def kraken_spike(liq: pd.DataFrame, cal, k=3.0, lag_days=None, zero_class="__config__"):
    """value(d) >= k * M30(d), M30 = median of the 30 most recent complete days strictly before d; d = D - lag.
    Zero days follow zero_class. PRIMARY (config.KRAKEN_ZERO_CLASS, Auditor bbba775e section 4): the 22 zeros are
    used as recorded ('real_zero', value 0). Report-only sensitivity S-KZ (config.KRAKEN_ZERO_SENS_MISSING): 'missing'
    = the as-of day abstains (vote not agreeing) and later medians skip it (the 30 most recent present days); nothing
    is imputed. A zero on a date absent from zero_class refuses (PinError)."""
    lag_days = K.KRAKEN_LAG_DAYS if lag_days is None else lag_days
    IO.nomix(liq)
    zc = K.KRAKEN_ZERO_CLASS if zero_class == "__config__" else zero_class
    l = _usable_for_lag(liq, lag_days)
    v = l.set_index("d")["value"].astype(float).sort_index()
    v = v[~v.index.duplicated(keep="first")]
    zeros = v.index[v == 0]
    if len(zeros):
        if zc is None:
            raise IO.PinError("Kraken zero days present but no zero classification is set")
        unk = [str(d.date()) for d in zeros if str(d.date()) not in zc]
        if unk:
            raise IO.PinError(f"Kraken zero on unclassified dates {unk[:5]}")
        v = v.drop(index=[d for d in zeros if zc[str(d.date())] != "real_zero"])
    v = v.dropna()
    med = v.rolling(30, min_periods=30).median().to_numpy(float)   # median of obs j-29..j
    asof = cal - pd.Timedelta(days=lag_days)
    pos_prior = v.index.searchsorted(asof, side="left") - 1          # last present day strictly before d
    ma = np.where(pos_prior >= 0, med[np.clip(pos_prior, 0, None)], np.nan) if len(v) else np.full(len(cal), np.nan)
    va = v.reindex(asof).to_numpy(float)
    with np.errstate(invalid="ignore"):
        sp = np.where(np.isfinite(va) & np.isfinite(ma), (va >= k * ma).astype(float), np.nan)
    return sp, l.set_index("d")["ts_utc"].reindex(asof).to_numpy()


def kraken_zero_counts_by_year(zero_class="__config__") -> dict:
    zc = K.KRAKEN_ZERO_CLASS if zero_class == "__config__" else zero_class
    out = {}
    for d, c in sorted((zc or {}).items()):
        if c == "missing":
            out[d[:4]] = out.get(d[:4], 0) + 1
    return out


def ath_window(close: np.ndarray, W: int) -> np.ndarray:
    """True iff some close in {t-W+1..t} was an ATH (C_s >= max C_u, u <= s; pinned daily closes, real candles)."""
    c = np.asarray(close, float)
    run = np.fmax.accumulate(np.nan_to_num(c, nan=-np.inf))
    is_ath = np.isfinite(c) & (c >= run)
    idx = np.where(is_ath, np.arange(len(c)), -10 ** 9)
    last = np.maximum.accumulate(idx)
    return (np.arange(len(c)) - last) < W


def h026(btc, fund, oi, liq, cal, zero_class="__config__", lags=None):
    lags = lags or {}
    IO.nomix(btc)
    close = on_cal(real_only(btc)["close"], cal)
    f7, _ = funding_f7(fund, cal, lags.get("funding"))
    drop10, _ = oi_drop(oi, cal, 0.10, lags.get("oi"))
    neg = np.where(np.isfinite(f7), (f7 <= 0).astype(float), np.nan)
    aw60 = ath_window(close, 60).astype(float)
    b = np.nan_to_num(aw60 * neg * drop10, nan=0.0) > 0
    c = np.zeros(len(cal), bool)
    if liq is not None:
        sp, _ = kraken_spike(liq, cal, 3.0, lags.get("kraken"), zero_class)
        c = np.nan_to_num(neg * drop10 * sp, nan=0.0) > 0
    return b, c


# ------------------------------------------------------------------ E3 (hourly only; 66 h lag)
def e3_premium(cb_1h: pd.DataFrame, vision_1h: pd.DataFrame, usdt_1h: dict, end=None) -> pd.Series:
    """prem = coinbase_close / (vision_close * U) - 1 on the hourly grid; coinbase close only on real Coinbase bars
    (no forward fill); U = median of the USDT/USD hourly closes clipped to [0.8, 1.2] (edge_v1 premium_series /
    usdt_rate logic, re-implemented on pinned inputs passed as parameters)."""
    IO.nomix(cb_1h, vision_1h, *usdt_1h.values())
    for o in (cb_1h, vision_1h, *usdt_1h.values()):
        IO.require_tf(o, "hourly")
    idx = pd.date_range(cb_1h.index[0], cb_1h.index[-1] if end is None else end, freq="h")
    cb = cb_1h["close"].reindex(idx)
    bn = vision_1h["close"].reindex(idx)
    rs = []
    for name, u in usdt_1h.items():
        x = u["close"]
        rs.append(x[(x >= 0.8) & (x <= 1.2)].rename(name))
    U = pd.concat(rs, axis=1, sort=True).reindex(idx).median(axis=1, skipna=True) if rs else pd.Series(np.nan, index=idx)
    prem = cb / (bn * U) - 1
    prem.attrs["timeframe"] = "hourly"
    return prem


def e3_states(prem: pd.Series):
    """Hourly E3 states (FULL/HALF) from the frozen sig_e3 + state_machine copy, started at the first usable hour
    (AMBIGUITY A-7, flagged: the plan's 'first usable state 2019-05-31 15:00 UTC'), default FULL."""
    votes, _ = PE.sig_e3(None, prem)
    ok = votes["FULL"] | votes["HALF"]
    p7 = prem.rolling(168, min_periods=120).mean()
    q = p7.rolling(8760, min_periods=180 * 24)
    usable = (p7.notna() & q.quantile(0.10).notna()).to_numpy()
    if not usable.any():
        return np.array([None] * len(prem), dtype=object), None
    start = int(np.argmax(usable))
    st = PE.state_machine(votes, start, "FULL")
    return st, prem.index[start]


def e3_daily(prem: pd.Series, cal, lag_h=None):
    """E3 vote at the close of day D (D+1 00:00 UTC): state == HALF at the last hour whose bar closed lag_h hours
    before the decision (bar ts + 1 h + lag_h <= decision time). Returns (vote, last bar ts used)."""
    lag_h = K.E3_LAG_H if lag_h is None else lag_h
    st, _first = e3_states(prem)
    hidx = prem.index
    dec = (cal + pd.Timedelta(days=1)).tz_localize("UTC")
    cutoff = dec - pd.Timedelta(hours=1 + lag_h)
    pos = hidx.searchsorted(cutoff, side="right") - 1
    vote = np.zeros(len(cal), bool); used = np.full(len(cal), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    for i, p in enumerate(pos):
        if p >= 0 and st[p] is not None:
            vote[i] = st[p] == "HALF"
            used[i] = np.datetime64(hidx[p].tz_convert(None))
    return vote, used


# ------------------------------------------------------------------ macro gate, co-sign, C4 (report-only)
def macro(btc: pd.DataFrame, fng: pd.Series, cal, fng_lag=None):
    fng_lag = K.MACRO_FNG_LAG if fng_lag is None else fng_lag
    IO.require_tf(btc, "daily")
    IO.nomix(btc, fng)
    F = daily_features(real_only(btc))
    f = fng.copy(); f.index = f.index + pd.Timedelta(days=fng_lag)
    fv = f.reindex(cal).to_numpy(float)
    pma, slope, roc = (on_cal(F[c], cal) for c in ("px_ma200", "ma200_slope20", "roc30"))
    with np.errstate(invalid="ignore"):
        c1 = np.isfinite(fv) & (fv <= K.MACRO_FNG_MAX)
        c2 = np.isfinite(pma) & np.isfinite(slope) & (pma < 0) & (slope < 0)
        c3 = np.isfinite(roc) & (roc <= K.MACRO_ROC_MAX)
    return c1, c2, c3


def c4_stable(stable: pd.Series, cal, lag_days=None):
    """Report-only: stablecoin supply 30-day change < 0 at as-of date t - 2 days."""
    lag_days = K.STABLE_LAG_DAYS if lag_days is None else lag_days
    IO.nomix(stable)
    s = stable[~stable.index.duplicated()].asfreq("D")
    ch = s / s.shift(30) - 1
    a = ch.reindex(cal - pd.Timedelta(days=lag_days)).to_numpy(float)
    return np.isfinite(a) & (a < 0), (cal - pd.Timedelta(days=lag_days))


def cosign(fng: pd.Series, funding_d: pd.Series, cal):
    """B3 co-sign at close t: (1) F&G <= 10 on some day of the 14 days ending t-1, or (2) Deribit funding_1d sets a new
    120-day low (<= each of the prior 119 values) on some day of the 14 days ending t. Leg (2) false before 2019-08-28."""
    IO.nomix(fng, funding_d)
    f = fng.reindex(cal).to_numpy(float)
    low = np.isfinite(f) & (f <= K.COSIGN_FNG_MAX)
    L = K.COSIGN_FNG_LAG
    lowl = np.zeros(len(cal), bool); lowl[L:] = low[:len(cal) - L]
    leg1 = pd.Series(lowl.astype(float)).rolling(K.COSIGN_FNG_DAYS, min_periods=1).max().to_numpy() > 0
    fd = funding_d.dropna()
    newlow = (fd <= fd.rolling(K.COSIGN_FUND_LOW_DAYS, min_periods=K.COSIGN_FUND_LOW_DAYS).min()) & \
             fd.rolling(K.COSIGN_FUND_LOW_DAYS, min_periods=K.COSIGN_FUND_LOW_DAYS).count().eq(K.COSIGN_FUND_LOW_DAYS)
    nl = newlow.astype(float).reindex(cal).fillna(0.0).to_numpy()
    leg2 = pd.Series(nl).rolling(K.COSIGN_FUND_LOOKBACK, min_periods=1).max().to_numpy() > 0
    leg2 &= cal >= pd.Timestamp(K.COSIGN_FUND_FIRST)
    return leg1 | leg2, leg1, leg2


# ------------------------------------------------------------------ ETH / SOL ratio states
def ratio_state(x: pd.DataFrame, btc: pd.DataFrame, cal):
    """(eligible, both_real, z) on cal. eligible: real candle on t and >= 200 real candles through t.
    z = R_t / mean(R over the 200 most recent both-real days incl. t) - 1, R = close_X / close_BTC."""
    IO.nomix(x, btc)
    xr = real_only(x)["close"]; br = real_only(btc)["close"]
    nreal = pd.Series(1.0, index=xr.index).cumsum().reindex(cal).ffill().fillna(0).to_numpy()
    realx = pd.Series(True, index=xr.index).reindex(cal, fill_value=False).to_numpy(bool)
    both = pd.concat([xr, br], axis=1, join="inner")
    R = both.iloc[:, 0] / both.iloc[:, 1]
    M = R.rolling(K.RATIO_WINDOW, min_periods=K.RATIO_WINDOW).mean()
    z = (R / M - 1).reindex(cal).to_numpy(float)
    both_real = pd.Series(True, index=R.index).reindex(cal, fill_value=False).to_numpy(bool)
    elig = realx & (nreal >= K.ELIG_REAL_CANDLES)
    return elig, both_real, z


# ------------------------------------------------------------------ assembly
@dataclass
class Voters:
    cal: pd.DatetimeIndex
    votes: dict                 # name -> bool array (availability applied)
    ero: np.ndarray
    c4: np.ndarray
    cosign: np.ndarray
    ratio: dict                 # "ETH"/"SOL" -> (elig, both_real, z)
    meta: dict = field(default_factory=dict)


def availability(cal, name) -> np.ndarray:
    return cal >= pd.Timestamp(K.VOTER_FIRST[name])


def assemble(cal, raw: dict, ratio: dict, ero, c4, cs) -> Voters:
    votes = {k: (np.asarray(raw[k], bool) & availability(cal, k)) for k in ALL_VOTERS}
    return Voters(cal=cal, votes=votes, ero=np.asarray(ero, bool), c4=np.asarray(c4, bool), cosign=np.asarray(cs, bool), ratio=ratio)


def compute(inp: dict, cal=None, e3_lag_h=None, zero_class="__config__", lags=None) -> Voters:
    """inp keys: candles {BTC, ETH, SOL, ...}, fng, cm_cycle, funding_d, schedule, fund, oi, liq, stable, e3 (premium
    hourly series or None when its inputs are not all pinned)."""
    cal = calendar() if cal is None else cal
    btc = inp["candles"]["BTC"]
    raw = {"TT": tt_vote(btc, cal), "SMA10": sma10_vote(btc, cal), "W20": w20_vote(btc, cal), "PS": ps_vote(btc, cal)}
    raw["V5T"], raw["V5B"] = v5_votes(inp["cm_cycle"], inp["fng"], inp["funding_d"], inp["schedule"], cal)
    raw["H26b"], raw["H26c"] = h026(btc, inp["fund"], inp["oi"], inp["liq"], cal, zero_class, lags)
    if inp.get("e3") is None:
        raise IO.PinError("E3 premium inputs are not all pinned (USDT/USD placeholders open); E3 cannot be computed")
    raw["E3"], _ = e3_daily(inp["e3"], cal, e3_lag_h)
    c1, c2, c3 = macro(btc, inp["fng"], cal)
    ero = c1 & c2 & c3
    c4 = c4_stable(inp["stable"], cal)[0] if inp.get("stable") is not None else np.zeros(len(cal), bool)
    cs, _, _ = cosign(inp["fng"], inp["funding_d"], cal)
    ratio = {a: ratio_state(inp["candles"][a], btc, cal) for a in ("ETH", "SOL") if a in inp["candles"]}
    V = assemble(cal, raw, ratio, ero, c4, cs)
    V.meta.update(c1=c1, c2=c2, c3=c3)
    return V


def load_inputs(ctx: IO.Ctx, tickers=("BTC", "ETH", "SOL")) -> dict:
    """Load every primary-arm input from pins (load only; no returns are computed here)."""
    inp = {"candles": {t: IO.load_candles(ctx, t) for t in tickers},
           "fng": IO.load_fng(ctx), "cm_cycle": IO.load_cm_cycle(ctx), "funding_d": IO.load_deribit_funding(ctx),
           "schedule": IO.load_v5_schedule(ctx), "dtb3": IO.load_dtb3(ctx),
           "fund": IO.load_binance_funding(ctx), "oi": IO.load_binance_oi(ctx), "liq": IO.load_kraken_liq(ctx),
           "stable": IO.load_stablecoin(ctx)}
    if any(not ctx.pins.get(n, (None, None))[1] for n in K.USDT_PINS):
        inp["e3"] = None
    else:
        usdt = {n: IO.load_hourly_close(ctx, n) for n in K.USDT_PINS}
        inp["e3"] = e3_premium(IO.load_hourly_close(ctx, "e3_coinbase_btc_1h"), IO.load_hourly_close(ctx, "e3_vision_btc_1h"),
                               usdt, end=pd.Timestamp(ctx.data_end, tz="UTC") + pd.Timedelta(hours=23))
    return inp
