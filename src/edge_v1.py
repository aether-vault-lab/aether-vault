"""Aether Vault edge tests v1 (Portfolio Manager / Grok Bot executor, 2026-11-29 CT). RESEARCH ONLY, never called by the live monitor.
Rules: research/EDGE_PREREG_v1.md (pre-registered, hash in prereg-registry/EDGE_MANIFEST.jsonl). Ideas: research/EDGE_CANDIDATES_2026-11-29.md.

    venv-edge/bin/python src/edge_v1.py --verify-prereg
    venv-edge/bin/python src/edge_v1.py --run            -> results/edge_v1/*.json|csv|md
Every number written comes from downloaded files on this box. No parameter here may change after results are seen (prereg section 0).
"""
from __future__ import annotations
import argparse, hashlib, json, math, sys, time
from collections import deque
from pathlib import Path
from statistics import NormalDist
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
RAW = ROOT / "history" / "hourly" / "raw"
OUT = ROOT / "results" / "edge_v1"
PANEL = ROOT / "store" / "learning" / "allcoin_daily_panel.parquet"
END_H = pd.Timestamp("2026-11-26 23:00", tz="UTC")
FEE, FEE_SENS = 0.0050, 0.0090
SLIP_LIQ, SLIP_MID, SLIP_LOW = 0.0010, 0.0030, 0.0100   # >= $50M, $5M-$50M, < $5M (gap filled conservatively before the run; see CODE record)
ST_RATE, LT_RATE = 0.37, 0.238
NEED, WIN, LOCK_H = 12, 24, 14 * 24
SEED = 20261129

# ---------------------------------------------------------------- hourly data
def load_cb_hourly(sym, end=END_H):
    d = pd.read_parquet(RAW / "coinbase" / f"{sym}.parquet", columns=["ts", "open", "close"])
    d = d.drop_duplicates("ts").set_index("ts").sort_index()
    d = d[d.index <= end]
    idx = pd.date_range(d.index[0], end, freq="h")
    d = d.reindex(idx)
    d["has"] = d["close"].notna()
    d["close"] = d["close"].ffill()
    return d


def daily_close_from_hourly(close: pd.Series) -> pd.Series:
    return close.resample("D").last()     # close of the last hour of each UTC day (carried forward)


def per_hour(daily: pd.Series, idx: pd.DatetimeIndex) -> np.ndarray:
    return daily.reindex(idx.floor("D")).values


def rolling_count(v: np.ndarray, win=WIN) -> np.ndarray:
    c = np.cumsum(np.nan_to_num(v.astype(float)))
    out = c.copy(); out[win:] = c[win:] - c[:-win]
    return out


def state_machine(votes: dict, start: int, init_default: str, need=NEED, win=WIN, lock=LOCK_H):
    """votes: state -> bool array (True = raw condition for that state held at hour i). Returns array of state names from `start`."""
    names = list(votes)
    cnt = {k: rolling_count(np.asarray(v, dtype=bool), win) for k, v in votes.items()}
    n = len(next(iter(votes.values())))
    out = np.empty(n, dtype=object); out[:start] = None
    s = next((k for k in names if votes[k][start]), init_default)
    last = -10 ** 9
    for i in range(start, n):
        for t in names:
            if t != s and cnt[t][i] >= need and i - last >= lock:
                s, last = t, i
                break
        out[i] = s
    return out

# ---------------------------------------------------------------- signals (each uses only data available at the end of hour i)
def sig_e1(btc: pd.DataFrame):
    dc = daily_close_from_hourly(btc["close"])
    sma = dc.rolling(200, min_periods=200).mean().shift(1)          # completed days <= T-1
    s = per_hour(sma, btc.index)
    c = btc["close"].values
    ok = ~np.isnan(s)
    return dict(ON=ok & (c > s), OFF=ok & (c <= s)), dict(sma200=s)


def funding_binance(lag_h=1):
    f = pd.read_parquet(ROOT / "history/indicators/funding_binance_BTCUSDT.parquet", columns=["ts_utc", "funding_rate"])
    f = f.drop_duplicates("ts_utc").set_index("ts_utc").sort_index()["funding_rate"]
    f7 = f.rolling(21, min_periods=21).mean()
    p90 = f7.rolling("365D", min_periods=540).quantile(0.90)
    p50 = f7.rolling("365D", min_periods=540).quantile(0.50)
    D = pd.DataFrame(dict(f7=f7, p90=p90, p50=p50))
    D.index = D.index + pd.Timedelta(hours=lag_h)                   # time it becomes usable
    return D


def funding_deribit():
    d = pd.read_csv(ROOT / "history/funding_deribit_BTC.csv", parse_dates=["date"]).set_index("date").sort_index()["funding_1d"]
    f7 = d.rolling(7, min_periods=7).mean()
    p90 = f7.rolling(365, min_periods=180).quantile(0.90); p50 = f7.rolling(365, min_periods=180).quantile(0.50)
    D = pd.DataFrame(dict(f7=f7, p90=p90, p50=p50))
    D.index = D.index.tz_localize("UTC") + pd.Timedelta(days=1)    # day d usable from d+1 00:00 UTC
    return D


def asof_hourly(D: pd.DataFrame, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """value usable at the END of hour i (decision time idx[i] + 1h): last row with usable_time <= idx[i] + 1h."""
    t = pd.DataFrame({"t": (idx + pd.Timedelta(hours=1)).astype("datetime64[ns, UTC]"), "k": np.arange(len(idx))})
    R = D.copy(); R.index = R.index.astype("datetime64[ns, UTC]"); R = R.rename_axis("t").reset_index()
    m = pd.merge_asof(t.sort_values("t"), R.sort_values("t"), on="t", direction="backward")
    return m.set_index("k").sort_index().drop(columns="t")


def sig_e2(btc: pd.DataFrame, D: pd.DataFrame):
    A = asof_hourly(D, btc.index)
    ok = A[["f7", "p90", "p50"]].notna().all(axis=1).values
    return dict(FULL=ok & (A.f7.values < A.p50.values), HALF=ok & (A.f7.values > A.p90.values)), A


def usdt_rate(idx):
    rs = []
    for src in ("coinbase", "bitstamp", "bitfinex", "kraken"):
        u = pd.read_parquet(RAW / src / "_USDT.parquet", columns=["ts", "close"]).drop_duplicates("ts").set_index("ts")["close"]
        u = u[(u >= 0.8) & (u <= 1.2)]
        rs.append(u.rename(src))
    R = pd.concat(rs, axis=1).reindex(idx)
    return R.median(axis=1, skipna=True)


def premium_series(btc: pd.DataFrame):
    bn = pd.read_parquet(RAW / "binance_vision_usdt" / "BTC.parquet", columns=["ts", "close"]).drop_duplicates("ts").set_index("ts")["close"]
    bn = bn.reindex(btc.index)
    cb = btc["close"].where(btc["has"])                                # only real Coinbase candles
    U = usdt_rate(btc.index)
    return cb / (bn * U) - 1


def sig_e3(btc: pd.DataFrame, prem: pd.Series | None = None):
    if prem is None: prem = premium_series(btc)
    p7 = prem.rolling(168, min_periods=120).mean()
    p10 = p7.rolling(8760, min_periods=180 * 24).quantile(0.10)
    p50 = p7.rolling(8760, min_periods=180 * 24).quantile(0.50)
    ok = (p7.notna() & p10.notna() & p50.notna()).values
    return dict(FULL=ok & (p7.values > p50.values), HALF=ok & (p7.values < p10.values)), dict(prem=prem.values, p7=p7.values)


def e5_inputs(btc: pd.DataFrame):
    dc = daily_close_from_hourly(btc["close"])
    r = np.log(dc).diff()
    rv30 = (r.rolling(30, min_periods=30).std() * np.sqrt(365)).shift(1)      # completed days <= T-1
    x = rv30[rv30.index >= pd.Timestamp("2016-01-01", tz="UTC")]
    lr = x.expanding(min_periods=365).median().reindex(rv30.index)
    tgt = np.minimum(1.0, lr / rv30)
    return per_hour(tgt, btc.index), per_hour(rv30, btc.index)

# ---------------------------------------------------------------- simulator (hourly or daily bars; fills at the next bar's open)
class Sim:
    def __init__(self, idx, assets, O, C, H, cost, tax, sweep=None, min_frac=0.0):
        self.idx, self.assets, self.O, self.C, self.H = idx, list(assets), O, C, H
        self.ai = {a: j for j, a in enumerate(self.assets)}
        self.cost = cost            # callable(i, j) -> per-side cost
        self.tax, self.sweep, self.min_frac = tax, sweep, min_frac
        self.cash = 10_000.0; self.lots = {a: [] for a in self.assets}
        self.real = {}; self.carry = 0.0; self.taxes = 0.0; self.fees = 0.0
        self.fills = 0; self.traded = 0.0; self.trade_log = []

    def qty(self, a): return sum(l[0] for l in self.lots[a])

    def value(self, i, px="C"):
        P = self.C if px == "C" else self.O
        return self.cash + sum(self.qty(a) * P[i, self.ai[a]] for a in self.assets if self.lots[a])

    def weights(self, i):
        V = self.value(i)
        return {a: self.qty(a) * self.C[i, self.ai[a]] / V for a in self.assets if self.lots[a]}

    def _sell(self, a, q, px, i, c, why):
        t = self.idx[i]; net = px * (1 - c); left = q; st = lt = 0.0
        L = self.lots[a]
        while left > 1e-15 and L:
            lq, ub, bt = L[0]; take = min(lq, left)
            g = take * net - take * ub
            if t >= bt + pd.DateOffset(years=1) + pd.Timedelta(days=1): lt += g
            else: st += g
            if take >= lq - 1e-15: L.pop(0)
            else: L[0][0] = lq - take
            left -= take
        y = t.year; s0, l0 = self.real.get(y, (0.0, 0.0)); self.real[y] = (s0 + st, l0 + lt)
        self.cash += q * net; self.fees += q * px * c; self.fills += 1; self.traded += q * px
        self.trade_log.append((str(t), a, "SELL", q * px, why, st, lt))

    def _buy(self, a, dollars, px, i, c, why):
        if not dollars > 0: return                                   # fix: a zero-dollar buy created a NaN-basis lot (CUR)
        q = dollars * (1 - c) / px
        self.lots[a].append([q, dollars / q, self.idx[i]])
        self.cash -= dollars; self.fees += dollars * c; self.fills += 1; self.traded += dollars
        self.trade_log.append((str(self.idx[i]), a, "BUY", dollars, why, 0.0, 0.0))

    def force_sell(self, a, px, i, why="delisted"):
        q = self.qty(a)
        if q > 0: self._sell(a, q, px, i, self.cost(i, self.ai[a]), why)

    def fill(self, i, targets, why="", decided=None):
        """targets: asset -> weight (missing = 0). Executes at the OPEN of bar i."""
        d = decided if decided is not None else i - 1
        V = self.value(i, "O")
        held = {a for a in self.assets if self.lots[a]}
        names = held | {a for a, w in targets.items() if w > 0}
        sells, buys = [], []
        for a in names:
            j = self.ai[a]; px = self.O[i, j]
            if not self.H[i, j]: continue
            cur = self.qty(a) * px; dlt = targets.get(a, 0.0) * V - cur
            reweight = a in held and targets.get(a, 0.0) > 0
            if reweight and abs(dlt) < self.min_frac * V: continue
            if abs(dlt) < 1e-9 * V: continue
            (sells if dlt < 0 else buys).append((a, dlt, px, j))
        for a, dlt, px, j in sells:
            q = min(self.qty(a), -dlt / px) if targets.get(a, 0.0) > 0 else self.qty(a)
            self._sell(a, q, px, i, self.cost(d, j), why)
        need = sum(b[1] for b in buys)
        scale = min(1.0, self.cash / need) if need > 0 else 1.0
        for a, dlt, px, j in buys:
            if dlt * scale > 0: self._buy(a, dlt * scale, px, i, self.cost(d, j), why)
        if self.sweep and self.cash > 0.005 * V:
            j = self.ai[self.sweep]; self._buy(self.sweep, self.cash, self.O[i, j], i, self.cost(d, j), "sweep")

    def fill_trades(self, i, trades, why="", decided=None, fund="BTC"):
        """trades: list of (asset, kind, x): kind 'buyV' = buy x * portfolio value (funded by selling `fund`), 'sellQ' = sell fraction x
        of the asset's quantity (proceeds swept into `fund`). Executes at the OPEN of bar i."""
        d = decided if decided is not None else i - 1
        V = self.value(i, "O"); jf = self.ai[fund]; pf = self.O[i, jf]
        need = 0.0
        for a, k, x in trades:
            j = self.ai[a]
            if not self.H[i, j]: continue
            if k == "sellQ" and self.qty(a) > 0: self._sell(a, self.qty(a) * x, self.O[i, j], i, self.cost(d, j), why)
            elif k == "buyV": need += x * V
        short = need - self.cash
        if short > 0 and self.qty(fund) > 0:
            self._sell(fund, min(self.qty(fund), short / (pf * (1 - self.cost(d, jf)))), pf, i, self.cost(d, jf), "fund " + why)
        scale = min(1.0, self.cash / need) if need > 0 else 1.0
        for a, k, x in trades:
            j = self.ai[a]
            if k == "buyV" and self.H[i, j]: self._buy(a, x * V * scale, self.O[i, j], i, self.cost(d, j), why)
        if self.cash > 0.005 * V: self._buy(fund, self.cash, pf, i, self.cost(d, jf), "sweep")

    def year_end(self, i):
        y = self.idx[i].year
        st, lt = self.real.get(y, (0.0, 0.0))
        tax, self.carry = tax_due(st, lt, self.carry)
        if self.tax and tax > 0:
            V = self.value(i); f = max(0.0, 1 - tax / V)
            self.cash *= f
            for a in self.assets:
                for l in self.lots[a]: l[0] *= f
            self.taxes += tax

    def liquidation_after_tax(self, i):
        st = lt = 0.0; t = self.idx[i]; V = self.cash
        for a in self.assets:
            j = self.ai[a]; net = self.C[i, j] * (1 - self.cost(i, j))
            for lq, ub, bt in self.lots[a]:
                g = lq * (net - ub); V += lq * net
                if t >= bt + pd.DateOffset(years=1) + pd.Timedelta(days=1): lt += g
                else: st += g
        s0, l0 = self.real.get(t.year, (0.0, 0.0))
        tax, _ = tax_due(s0 + st, l0 + lt, self.carry)
        return (V - tax) if self.tax else V, dict(unrealised_st=round(st, 2), unrealised_lt=round(lt, 2), final_tax=round(tax, 2))


def tax_due(st, lt, carry):
    st = st + carry
    if st < 0: lt += st; st = 0.0
    if lt < 0: st += lt; lt = 0.0
    if st < 0: return 0.0, st
    return ST_RATE * st + LT_RATE * lt, 0.0


def run_sim(idx, assets, O, C, H, start, end, policy, cost, tax, sweep=None, min_frac=0.0, mark_hour=None, recorder=None):
    S = Sim(idx, assets, O, C, H, cost, tax, sweep, min_frac)
    pend = None; marks = []; mt = []
    years = idx.year
    for i in range(start, end + 1):
        if pend is not None:
            tg, why, d = pend
            if isinstance(tg, list):                                   # explicit trades (CUR)
                if H[i, S.ai["BTC"]]: S.fill_trades(i, tg, why, d); pend = None
            else:
                held = {a for a in S.assets if S.lots[a]}
                need = {a for a, w in tg.items() if w > 0 and a not in held} | {a for a in held if tg.get(a, 0) == 0}
                need |= {a for a in tg if a in ("BTC", "ETH") and a in S.ai}
                if all(H[i, S.ai[a]] for a in need):
                    S.fill(i, tg, why, d); pend = None
        r = policy(i, S, pend is not None)
        if r is not None and i < end:
            pend = (r[0], r[1], i)
        if mark_hour is None or idx[i].hour == mark_hour:
            marks.append(S.value(i)); mt.append(idx[i])
            if recorder is not None: recorder(i, S)
        if i == end or years[i + 1 if i + 1 < len(idx) else i] != years[i]:
            if i != end: S.year_end(i)
    at, unr = S.liquidation_after_tax(end)
    return S, pd.Series(marks, index=pd.DatetimeIndex(mt)), at, unr

# ---------------------------------------------------------------- policies
def series_policy(start, targets_at):
    """targets_at(i) -> dict; issue an order at `start` and whenever the target changes."""
    st = {"last": None}
    def pol(i, S, pending):
        t = targets_at(i)
        if t is None: return None
        key = tuple(sorted(t.items()))
        if st["last"] is None or key != st["last"]:
            if pending: return None
            st["last"] = key
            return (t, "signal")
        return None
    return pol


def e5_policy(start, tgt, lock=LOCK_H):
    st = dict(votes=deque(maxlen=WIN), last=-10 ** 9, init=False)
    def pol(i, S, pending):
        T = tgt[i]
        if not np.isfinite(T): return None
        if not st["init"]:
            st["init"] = True; st["last"] = i
            return ({"BTC": float(T)}, "init")
        w = S.weights(i).get("BTC", 0.0)
        st["votes"].append(abs(T - w) >= 0.20)
        if not pending and sum(st["votes"]) >= NEED and i - st["last"] >= lock:
            st["last"] = i; st["votes"].clear()
            return ({"BTC": float(T)}, "reweight")
        return None
    return pol

# ---------------------------------------------------------------- metrics and statistics
def metrics(marks: pd.Series, S: Sim, after_tax_end: float, start_val=10_000.0):
    v = marks.values; d = marks.index
    yrs = (d[-1] - d[0]).total_seconds() / (365.25 * 86400)
    r = np.diff(v) / v[:-1]
    neg = r[r < 0]
    dd = float((v / np.maximum.accumulate(v) - 1).min())
    st = sum(x[0] for x in S.real.values()); lt = sum(x[1] for x in S.real.values())
    pos_st = sum(max(0, x[0]) for x in S.real.values()); pos_lt = sum(max(0, x[1]) for x in S.real.values())
    return dict(start=str(d[0].date()), end=str(d[-1].date()), years=round(yrs, 2), end_value=round(v[-1], 2),
                cagr=round((v[-1] / start_val) ** (1 / yrs) - 1, 4), max_dd=round(dd, 4),
                sharpe=round(float(r.mean() / r.std() * np.sqrt(365)), 3) if r.std() > 0 else 0.0,
                sortino=round(float(r.mean() / np.sqrt((np.minimum(r, 0) ** 2).mean()) * np.sqrt(365)), 3) if len(neg) else None,
                fills=S.fills, fills_per_year=round(S.fills / yrs, 1), turnover_per_year=round(S.traded / np.mean(v) / yrs, 2),
                fees_paid=round(S.fees, 2), realised_st=round(st, 2), realised_lt=round(lt, 2),
                st_share_of_realised_gains=round(pos_st / (pos_st + pos_lt), 3) if pos_st + pos_lt > 0 else None,
                after_tax_end=round(after_tax_end, 2), cagr_after_tax=round((after_tax_end / start_val) ** (1 / yrs) - 1, 4))


def active_daily(m_s: pd.Series, m_b: pd.Series):
    j = m_s.index.intersection(m_b.index)
    return (np.log(m_s[j]).diff() - np.log(m_b[j]).diff()).dropna()


def stationary_bootstrap_p(a: np.ndarray, block=30, reps=5000, seed=SEED):
    rng = np.random.default_rng(seed); n = len(a); p = 1 / block; mu = a.mean(); x = a - mu   # null: mean 0
    cnt = 0
    for _ in range(reps):
        idx = np.empty(n, dtype=int); k = rng.integers(n)
        for t in range(n):
            if t > 0 and rng.random() >= p: k = (k + 1) % n
            elif t > 0: k = rng.integers(n)
            idx[t] = k
        if x[idx].mean() >= mu: cnt += 1
    return (cnt + 1) / (reps + 1)


def fast_bootstrap_p(a, block=30, reps=5000, seed=SEED):
    """vectorised stationary bootstrap (same algorithm as stationary_bootstrap_p)."""
    rng = np.random.default_rng(seed); n = len(a); mu = a.mean(); x = a - mu
    new = rng.random((reps, n)) < 1 / block; new[:, 0] = True
    starts = rng.integers(0, n, (reps, n))
    pos = np.arange(n)[None, :].repeat(reps, 0)
    last_new = np.where(new, pos, 0); last_new = np.maximum.accumulate(last_new, axis=1)
    st = np.take_along_axis(starts, last_new, 1)
    idx = (st + pos - last_new) % n
    means = x[idx].mean(axis=1)
    return float(((means >= mu).sum() + 1) / (reps + 1))


_N = NormalDist()
def dsr(a: np.ndarray, trial_srs: list, N: int):
    sr = a.mean() / a.std(ddof=1); T = len(a)
    g = float(((a - a.mean()) ** 3).mean() / a.std() ** 3); k = float(((a - a.mean()) ** 4).mean() / a.std() ** 4)
    var = float(np.var(trial_srs, ddof=1)); EG = 0.5772156649
    sr0 = math.sqrt(var) * ((1 - EG) * _N.inv_cdf(1 - 1 / N) + EG * _N.inv_cdf(1 - 1 / (N * math.e)))
    den = math.sqrt(max(1e-12, 1 - g * sr + (k - 1) / 4 * sr * sr))
    return dict(active_sr_annual=round(sr * math.sqrt(365), 3), sr0_annual=round(sr0 * math.sqrt(365), 3),
                dsr=round(_N.cdf((sr - sr0) * math.sqrt(T - 1) / den), 4), psr0=round(_N.cdf(sr * math.sqrt(T - 1) / den), 4))


def split_ratio(m: pd.Series, a, b):
    tz = "UTC" if m.index.tz is not None else None
    a, b = pd.Timestamp(a, tz=tz), pd.Timestamp(b, tz=tz)
    x = m[(m.index >= a) & (m.index <= b)]
    return float(x.iloc[-1] / x.iloc[0]) if len(x) > 1 else None


def verify_prereg():
    M = ROOT / "prereg-registry" / "EDGE_MANIFEST.jsonl"
    L = M.read_bytes().splitlines(); ok = True; latest = {}
    for i, l in enumerate(L):
        r = json.loads(l)
        ok &= r["prev_line_sha256"] == (hashlib.sha256(L[i - 1]).hexdigest() if i else "GENESIS")
        h = r.pop("manifest_hash"); ok &= h == hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()
        for p, v in r["files"].items(): latest[p] = v["sha256"]
    for p, h in latest.items():
        cur = hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        if cur != h: print("MISMATCH", p); ok = False
    print("EDGE_MANIFEST chain + latest file hashes:", "OK" if ok else "FAIL")
    return ok

# ================================================================ hourly trials
W_MAIN = ("2019-01-01 00:00", "2026-11-26 23:00")
W_E2 = ("2020-07-01 00:00", "2026-10-31 23:00")
W_E2D = ("2020-05-01 00:00", "2026-11-26 23:00")
W_E3 = ("2019-06-01 00:00", "2026-11-26 23:00")
W_CW = ("2020-07-01 00:00", "2026-10-31 23:00")
C3C4 = "2022-11-09"


def hourly_frame():
    btc = load_cb_hourly("BTC"); eth = load_cb_hourly("ETH").reindex(btc.index)
    eth["has"] = eth["has"].fillna(False).astype(bool)
    idx = btc.index; assets = ["BTC", "ETH"]
    C = np.column_stack([btc.close.values, eth.close.ffill().values])
    Hh = np.column_stack([btc.has.values, eth.has.values])
    O = np.column_stack([btc.open.values, eth.open.values])
    prevC = np.vstack([C[:1], C[:-1]])
    O = np.where(np.isnan(O), prevC, O)
    return btc, idx, assets, O, C, Hh


def hourly_targets(btc, idx, which, lag_h=1):
    if which == "E1":
        votes, _ = sig_e1(btc); w = dict(ON=1.0, OFF=0.0); dflt = "ON"
    elif which == "E2":
        votes, _ = sig_e2(btc, funding_binance(lag_h)); w = dict(FULL=1.0, HALF=0.5); dflt = "FULL"
    elif which == "E2D":
        votes, _ = sig_e2(btc, funding_deribit()); w = dict(FULL=1.0, HALF=0.5); dflt = "FULL"
    elif which == "E3":
        votes, _ = sig_e3(btc); w = dict(FULL=1.0, HALF=0.5); dflt = "FULL"
    return votes, w, dflt


def hourly_run(which, window, fee=FEE, tax=True, ctx=None, lag_h=1, recorder=None):
    btc, idx, assets, O, C, Hh = ctx
    s = idx.get_loc(pd.Timestamp(window[0], tz="UTC")); e = idx.get_loc(pd.Timestamp(window[1], tz="UTC"))
    cost = lambda i, j: fee + SLIP_LIQ
    if which == "BH":
        pol = series_policy(s, lambda i: {"BTC": 1.0})
    elif which == "BH6040":
        pol = series_policy(s, lambda i: {"BTC": 0.6, "ETH": 0.4})
    elif which == "E5":
        tgt, _ = e5_inputs(btc); pol = e5_policy(s, tgt)
    else:
        votes, w, dflt = hourly_targets(btc, idx, which, lag_h)
        states = state_machine(votes, s, dflt)
        pol = series_policy(s, lambda i: {"BTC": w[states[i]]} if w[states[i]] > 0 else {})
    S, marks, at, unr = run_sim(idx, assets, O, C, Hh, s, e, pol, cost, tax, mark_hour=23, recorder=recorder)
    return S, marks, at, unr


# ================================================================ daily trials
D_START, D_END = "2022-01-03", "2026-11-26"


def daily_frame():
    P = pd.read_parquet(PANEL)
    assets = sorted(P.asset.unique())
    dates = pd.date_range("2016-01-01", D_END, freq="D")
    O = np.full((len(dates), len(assets)), np.nan); C = O.copy(); Hd = np.zeros_like(O, dtype=bool)
    for j, a in enumerate(assets):
        d = pd.read_csv(ROOT / "history" / "universe" / f"cb_{a}.csv", parse_dates=["date"]).drop_duplicates("date").set_index("date").sort_index()
        d = d[(d.close > 0)].reindex(dates)
        Hd[:, j] = d.close.notna().values
        C[:, j] = d.close.ffill().values; O[:, j] = d.open.values
    prevC = np.vstack([C[:1], C[:-1]]); O = np.where(np.isnan(O), prevC, O)
    return P, assets, dates, O, C, Hd


def ta_scores(rows: pd.DataFrame):
    import monitor
    return np.array([monitor.score_row(r)[0] for r in rows.itertuples(index=False)])


GBT_FEATS = ["px_ma20", "px_ma50", "px_ma200", "ma50_slope10", "ma200_slope20", "roc7", "roc30", "roc90", "rsi14d", "rs_btc_7",
             "rs_btc_30", "rs_btc_90", "rs_univ_30_pct", "rs_univ_90_pct", "vol_z", "ldv", "atr14_pct", "rv30", "dd_ath", "brk90",
             "ext100", "lage", "btc_px_ma200", "btc_roc30", "breadth90", "fng"]


def gbt_table(P: pd.DataFrame):
    P = P[["asset", "date", "close"] + [c for c in GBT_FEATS if c in P.columns] + ["dv30_med", "age_days", "rank_ref"]].copy()
    P["ldv"] = np.log(P.dv30_med.where(P.dv30_med > 0)); P["lage"] = np.log1p(P.age_days.clip(lower=0))
    B = P[P.asset == "BTC"].set_index("date")
    P["btc_px_ma200"] = P.date.map(B.px_ma200); P["btc_roc30"] = P.date.map(B.roc30)
    ref = P[(P.rank_ref == 1) & (P.asset != "BTC") & P.rs_btc_90.notna()]
    P["breadth90"] = P.date.map(ref.groupby("date").rs_btc_90.apply(lambda x: float((x > 0).mean())))
    fg = pd.read_csv(ROOT / "history" / "fear_greed.csv", parse_dates=["date"]).set_index("date").fng
    P["fng"] = P.date.map(fg)
    # forward 30-day log return vs BTC (a coin whose data ends inside the window uses its last close)
    end = pd.Timestamp(D_END)
    P = P.sort_values(["asset", "date"])
    last = P.groupby("asset").date.transform("max"); lastc = P.groupby("asset").close.transform("last")
    key = P.set_index(["asset", "date"]).close
    tgt_date = P.date + pd.Timedelta(days=30)
    c30 = pd.Series(key.reindex(list(zip(P.asset, tgt_date))).values, index=P.index)
    c30 = c30.where(tgt_date <= last, lastc)
    btc30 = tgt_date.map(B.close)
    P["fwd_ex"] = np.log(c30 / P.close) - np.log(btc30.values / P.date.map(B.close).values)
    P.loc[tgt_date > end, "fwd_ex"] = np.nan
    P["y"] = P.groupby("date").fwd_ex.rank(pct=True) - 0.5
    return P


def gbt_fit(T: pd.DataFrame, refit: pd.Timestamp, shuffle_seed=None):
    from sklearn.ensemble import HistGradientBoostingRegressor
    wk = ((T.date - pd.Timestamp("2016-01-03")).dt.days % 7 == 0) & (T.date >= "2016-01-03")
    m = wk & (T.dv30_med >= 1e6) & (T.age_days >= 90) & (T.asset != "BTC") & (T.date <= refit - pd.Timedelta(days=31)) & T.fwd_ex.notna()
    X = T.loc[m]
    assert (X.date + pd.Timedelta(days=30) <= refit - pd.Timedelta(days=1)).all()      # purge check (prereg section 6)
    y = X.groupby("date").fwd_ex.rank(pct=True) - 0.5
    if shuffle_seed is not None:
        rng = np.random.default_rng(shuffle_seed)
        y = y.groupby(X.date).transform(lambda v: rng.permutation(v.values))
    mdl = HistGradientBoostingRegressor(learning_rate=0.05, max_iter=300, max_leaf_nodes=15, min_samples_leaf=200,
                                        l2_regularization=1.0, random_state=0)
    mdl.fit(X[GBT_FEATS].values, y.values)
    return mdl, int(m.sum())


def eligible(Pd: pd.DataFrame, Hnext: dict):
    r = Pd.copy()
    r["rk"] = r.dv30_med.rank(ascending=False, method="first")
    m = (r.age_days >= 180) & (r.dv30_med >= 5e6) & (r.rk <= 50) & (r.asset != "BTC") & r.asset.map(lambda a: Hnext.get(a, False))
    return r[m]


def daily_cost_fn(dv, fee):
    def c(i, j):
        v = dv[i, j]
        if j == BTCJ[0]: return fee + SLIP_LIQ
        if not np.isfinite(v): return fee + SLIP_LOW
        return fee + (SLIP_LIQ if v >= 5e7 else SLIP_MID if v >= 5e6 else SLIP_LOW)
    return c
BTCJ = [None]


def macro_gate_daily(P: pd.DataFrame, dates):
    fg = pd.read_csv(ROOT / "history" / "fear_greed.csv", parse_dates=["date"]).set_index("date").fng.reindex(dates)
    B = P[P.asset == "BTC"].set_index("date").reindex(dates)
    sc = pd.read_parquet(ROOT / "history/indicators/stablecoin_total_supply.parquet")
    sc = sc.set_index(sc.ts_utc.dt.tz_localize(None).dt.normalize()).circulating_usd.reindex(dates).ffill()
    ch = sc.shift(2) / sc.shift(32) - 1                                     # value for d usable after d+2
    n = (fg <= 20).astype(int) + ((B.px_ma200 < 0) & (B.ma200_slope20 < 0)).astype(int) + (B.roc30 <= -0.15).astype(int) + (ch < 0).astype(int)
    return pd.Series(np.where(n >= 3, 0.5, 1.0), index=dates), n


def daily_run(which, ctx, fee=FEE, tax=True, start=D_START, models=None, T=None, recorder=None):
    P, assets, dates, O, C, Hd, byday, dv = ctx
    ai = {a: j for j, a in enumerate(assets)}; BTCJ[0] = ai["BTC"]
    s = dates.get_loc(pd.Timestamp(start)); e = dates.get_loc(pd.Timestamp(D_END))
    cost = daily_cost_fn(dv, fee)
    reb = set(range(s, e + 1, 28))
    fg = pd.read_csv(ROOT / "history" / "fear_greed.csv", parse_dates=["date"]).set_index("date").fng.reindex(dates).values
    mult, _ = macro_gate_daily(P, dates)
    st = dict(init=False, cur={}, fire={}, false=dict(), t2={}, trim={})

    def hnext(i): return {a: bool(Hd[i + 1, ai[a]]) for a in assets} if i + 1 < len(dates) else {}

    def pol(i, S, pending):
        if pending: return None
        if not st["init"]:
            st["init"] = True; return ({"BTC": 1.0}, "init")
        if which == "BH": return None
        held = [a for a in assets if S.lots[a] and a != "BTC"]
        # delisting / dead coin: no candle for 3 consecutive days -> sell at last close
        dead = [a for a in held if i >= 2 and not Hd[i - 2:i + 1, ai[a]].any()]
        for a in dead: S.force_sell(a, C[i, ai[a]], i)
        Pd = byday.get(dates[i])
        if which in ("E4", "CTA"):
            if i not in reb:
                if dead: return ({a: w for a, w in S.weights(i).items()}, "after-delist sweep")
                return None
            if Pd is None: return None
            E = eligible(Pd, hnext(i))
            if len(E) == 0: rank = []
            elif which == "CTA":
                rank = list(E.assign(sc=ta_scores(E)).sort_values("sc", ascending=False).asset)
            else:
                yr = max(y for y in models if pd.Timestamp(f"{y}-01-01") <= dates[i])
                X = T.loc[(T.date == dates[i]) & T.asset.isin(E.asset)].set_index("asset").reindex(E.asset)
                rank = list(pd.Series(models[yr].predict(X[GBT_FEATS].values), index=E.asset.values).sort_values(ascending=False).index)
            held = [a for a in assets if S.lots[a] and a != "BTC"]
            keep = [a for a in held if a in rank[:10]]
            new = keep + [a for a in rank if a not in keep][:max(0, 5 - len(keep))]
            tg = {a: 0.06 for a in new}; tg["BTC"] = 1 - 0.06 * len(new)
            st.setdefault("log", []).append((str(dates[i].date()), new))
            return (tg, "rebalance")
        if which == "CUR":
            if Pd is None: return None
            E = eligible(Pd, hnext(i)); E = E.assign(sc=ta_scores(E)) if len(E) else E
            trades = []
            W = S.weights(i); alt_w = sum(w for a, w in W.items() if a != "BTC")
            m_ = float(mult.iloc[i])
            cond = {r.asset: (r.sc >= 70 and r.ext100 <= 1.6 and r.rsi14d <= 75) for r in E.itertuples()} if len(E) else {}
            for a in set(st["false"]) | set(cond):
                st["false"][a] = 0 if cond.get(a, False) else st["false"].get(a, 0) + 1
            room = max(0.0, 0.30 - alt_w)
            for a, ok in cond.items():
                if not ok: continue
                lf = st["fire"].get(a)
                rearmed = lf is None or (i - lf >= 14 and st.get("rearm", {}).get(a, False))
                if rearmed and room > 1e-9:
                    x = min(0.05 * m_, room); room -= x; trades.append((a, "buyV", x)); st["fire"][a] = i
                    st.setdefault("rearm", {})[a] = False; st["t2"][a] = i + 14
            for a in list(st["false"]):
                if st["false"][a] >= 3: st.setdefault("rearm", {})[a] = True
            for a, d2 in list(st["t2"].items()):
                if d2 == i:
                    del st["t2"][a]
                    if cond.get(a, False) and room > 1e-9:
                        x = min(0.05 * m_, room); room -= x; trades.append((a, "buyV", x))
            if Pd is not None:
                R = Pd.set_index("asset")
                for a in held:
                    if a in R.index and a not in dead:
                        r = R.loc[a]
                        if r.ext100 >= 2.5 and r.rsi14d >= 80 and fg[i] >= 75 and i - st["trim"].get(a, -99) >= 14:
                            trades.append((a, "sellQ", 0.5)); st["trim"][a] = i
            if dead and not trades: trades = [("BTC", "buyV", 0.0)]
            return (trades, "cur") if trades else None
        return None

    S = run_sim(dates, assets, O, C, Hd, s, e, pol, cost, tax, sweep="BTC" if which in ("E4", "CTA") else None,
                min_frac=0.02 if which in ("E4", "CTA") else 0.0, recorder=recorder)
    return S + (st,)


# ================================================================ orchestration
def regimes_daily(btc_h: pd.DataFrame):
    dc = daily_close_from_hourly(btc_h["close"])
    sma = dc.rolling(200, min_periods=200).mean().shift(1)
    r = np.log(dc).diff(); rv = (r.rolling(30, min_periods=30).std() * np.sqrt(365)).shift(1)
    return (dc > sma), rv


def summarize_pair(name, res, bench, splits, regime, rv):
    S, m, at, unr = res[:4]; Sb, mb, atb, _ = bench[:4]
    a = active_daily(m, mb)
    out = dict(name=name, **metrics(m, S, at), unrealised=unr)
    out["bench"] = metrics(mb, Sb, atb)
    out["beats_pre_tax"] = bool(m.iloc[-1] > mb.iloc[-1]); out["beats_after_tax"] = bool(at > atb)
    out["splits"] = {k: dict(strategy=split_ratio(m, *v), bench=split_ratio(mb, *v)) for k, v in splits.items()}
    yrs = sorted(set(m.index.year))
    out["calendar_years"] = {int(y): dict(strategy=split_ratio(m, f"{y}-01-01", f"{y}-12-31 23:59"), bench=split_ratio(mb, f"{y}-01-01", f"{y}-12-31 23:59")) for y in yrs}
    ad = a.copy(); ad.index = ad.index.tz_convert(None).normalize() if ad.index.tz is not None else ad.index.normalize()
    rg = regime.copy(); rg.index = rg.index.tz_convert(None) if rg.index.tz is not None else rg.index
    rvv = rv.copy(); rvv.index = rvv.index.tz_convert(None) if rvv.index.tz is not None else rvv.index
    g = rg.reindex(ad.index); v = rvv.reindex(ad.index)
    q = v.quantile([1 / 3, 2 / 3]).values
    out["regimes_active_ann"] = {"BTC above SMA200": float(ad[g == True].mean() * 365), "BTC below SMA200": float(ad[g == False].mean() * 365),
                                 "low vol": float(ad[v <= q[0]].mean() * 365), "mid vol": float(ad[(v > q[0]) & (v <= q[1])].mean() * 365),
                                 "high vol": float(ad[v > q[1]].mean() * 365), "days": int(len(ad))}
    out["bootstrap_p"] = fast_bootstrap_p(a.values)
    out["_active"] = a
    return out


def main_run():
    t0 = time.time(); OUT.mkdir(parents=True, exist_ok=True)
    assert verify_prereg(), "prereg hashes do not match"
    R = {}; log = []
    ctx = hourly_frame(); btc = ctx[0]
    regime, rv = regimes_daily(btc)
    sp_h = lambda w: {"C3": (w[0], C3C4), "C4": (C3C4, w[1])}
    # ---- hourly trials (primary costs, taxes on) + benchmarks on the same windows
    for name, which, w in (("E1", "E1", W_MAIN), ("E2", "E2", W_E2), ("E3", "E3", W_E3), ("E5", "E5", W_MAIN)):
        res = hourly_run(which, w, ctx=ctx); bh = hourly_run("BH", w, ctx=ctx)
        resP = hourly_run(which, w, ctx=ctx, tax=False); bhP = hourly_run("BH", w, ctx=ctx, tax=False)
        o = summarize_pair(name, resP, bhP, sp_h(w), regime, rv)
        o["after_tax_end"] = round(res[2], 2); o["bench"]["after_tax_end"] = round(bh[2], 2)
        o["beats_after_tax"] = bool(res[2] > bh[2]); o["taxes_paid_during"] = round(res[0].taxes, 2)
        o["cagr_after_tax"] = round((res[2] / 1e4) ** (1 / o["years"]) - 1, 4); o["bench"]["cagr_after_tax"] = round((bh[2] / 1e4) ** (1 / o["years"]) - 1, 4)
        sens = hourly_run(which, w, ctx=ctx, fee=FEE_SENS, tax=False); bhs = hourly_run("BH", w, ctx=ctx, fee=FEE_SENS, tax=False)
        o["sens_fee_0.9"] = dict(end=round(sens[1].iloc[-1], 2), bench_end=round(bhs[1].iloc[-1], 2), beats=bool(sens[1].iloc[-1] > bhs[1].iloc[-1]))
        o["trade_log"] = resP[0].trade_log
        R[name] = o; log.append(f"{name} done {time.time()-t0:.0f}s"); print(log[-1], flush=True)
    # E2 robustness
    for nm, which, w, lag in (("E2_lag24", "E2", W_E2, 24), ("E2_deribit", "E2D", W_E2D, 1)):
        resP = hourly_run(which, w, ctx=ctx, tax=False, lag_h=lag); bhP = hourly_run("BH", w, ctx=ctx, tax=False)
        o = summarize_pair(nm, resP, bhP, sp_h(w), regime, rv); o.pop("_active"); R[nm] = o
    # baselines / common window
    for nm, which in (("BH6040_main", "BH6040"),):
        resP = hourly_run(which, W_MAIN, ctx=ctx, tax=False); res = hourly_run(which, W_MAIN, ctx=ctx)
        bhP = hourly_run("BH", W_MAIN, ctx=ctx, tax=False)
        o = summarize_pair(nm, resP, bhP, sp_h(W_MAIN), regime, rv); o.pop("_active"); o["after_tax_end"] = round(res[2], 2); R[nm] = o
    cw = {}
    for which in ("BH", "BH6040", "E1", "E2", "E3", "E5"):
        r_ = hourly_run(which, W_CW, ctx=ctx, tax=False); ra = hourly_run(which, W_CW, ctx=ctx)
        cw[which] = metrics(r_[1], r_[0], ra[2])
    R["common_window_2020-07_2026-10"] = cw
    # E3 descriptive IC
    _, aux = sig_e3(btc)
    p7 = pd.Series(aux["p7"], index=btc.index)
    dc = daily_close_from_hourly(btc["close"])
    wk = pd.date_range("2019-06-03", "2026-11-16", freq="7D", tz="UTC")
    x = p7.reindex(wk - pd.Timedelta(hours=1)).values
    y = np.log(dc.reindex(wk + pd.Timedelta(days=6)).values / dc.reindex(wk - pd.Timedelta(days=1)).values)
    ok = np.isfinite(x) & np.isfinite(y)
    from scipy.stats import spearmanr
    ic = spearmanr(x[ok], y[ok]); R["E3_ic_weekly"] = dict(ic=round(float(ic.statistic), 4), p=round(float(ic.pvalue), 4), n=int(ok.sum()))
    log.append(f"hourly done {time.time()-t0:.0f}s"); print(log[-1], flush=True)

    # ---- daily trials
    P, assets, dates, O, C, Hd = daily_frame()
    byday = {d: g for d, g in P.groupby("date")}
    dv = P.pivot(index="date", columns="asset", values="dv30_med").reindex(index=dates, columns=assets).values
    dctx = (P, assets, dates, O, C, Hd, byday, dv)
    T = gbt_table(P)
    models = {}; ntrain = {}
    for y in range(2022, 2027):
        models[y], ntrain[y] = gbt_fit(T, pd.Timestamp(f"{y}-01-01"))
    R["E4_train_rows"] = ntrain
    log.append(f"gbt fitted {time.time()-t0:.0f}s"); print(log[-1], flush=True)
    sp_d = {"H1": ("2022-01-03", "2024-05-31"), "H2": ("2024-06-01", D_END)}
    bhP = daily_run("BH", dctx, tax=False); bh = daily_run("BH", dctx)
    bhs = daily_run("BH", dctx, fee=FEE_SENS, tax=False)
    rg_d = regime; rv_d = rv
    for nm in ("E4", "CTA", "CUR"):
        resP = daily_run(nm, dctx, tax=False, models=models, T=T); res = daily_run(nm, dctx, models=models, T=T)
        o = summarize_pair(nm, resP, bhP, sp_d, rg_d, rv_d)
        o["after_tax_end"] = round(res[2], 2); o["bench"]["after_tax_end"] = round(bh[2], 2)
        o["beats_after_tax"] = bool(res[2] > bh[2]); o["taxes_paid_during"] = round(res[0].taxes, 2)
        o["cagr_after_tax"] = round((res[2] / 1e4) ** (1 / o["years"]) - 1, 4); o["bench"]["cagr_after_tax"] = round((bh[2] / 1e4) ** (1 / o["years"]) - 1, 4)
        sens = daily_run(nm, dctx, fee=FEE_SENS, tax=False, models=models, T=T)
        o["sens_fee_0.9"] = dict(end=round(sens[1].iloc[-1], 2), bench_end=round(bhs[1].iloc[-1], 2), beats=bool(sens[1].iloc[-1] > bhs[1].iloc[-1]))
        o["trade_log"] = resP[0].trade_log; o["holdings_log"] = resP[4].get("log", [])[:200]
        R[nm] = o; log.append(f"{nm} done {time.time()-t0:.0f}s"); print(log[-1], flush=True)
    # BH 60/40 daily window for reference
    # E4 descriptive IC at rebalance dates on eligible coins + placebo
    from scipy.stats import spearmanr
    s = dates.get_loc(pd.Timestamp(D_START)); e = dates.get_loc(pd.Timestamp(D_END))
    rdates = [dates[i] for i in range(s, e + 1, 28) if dates[i] + pd.Timedelta(days=30) <= pd.Timestamp(D_END)]
    def ic_for(mods):
        ics = []
        for d in rdates:
            i = dates.get_loc(d); E = eligible(byday[d], {a: bool(Hd[i + 1, j]) for j, a in enumerate(assets)})
            X = T.loc[(T.date == d) & T.asset.isin(E.asset)]
            X = X[X.fwd_ex.notna()]
            if len(X) < 5: continue
            yr = max(y for y in mods if pd.Timestamp(f"{y}-01-01") <= d)
            ics.append(spearmanr(mods[yr].predict(X[GBT_FEATS].values), X.fwd_ex.values).statistic)
        return np.array(ics)
    ic_real = ic_for(models)
    def ic_ta():
        ics = []
        for d in rdates:
            i = dates.get_loc(d); E = eligible(byday[d], {a: bool(Hd[i + 1, j]) for j, a in enumerate(assets)})
            X = T.loc[(T.date == d) & T.asset.isin(E.asset)].set_index("asset")
            X = X[X.fwd_ex.notna()]
            if len(X) < 5: continue
            sc = ta_scores(E.set_index("asset").loc[X.index].reset_index())
            ics.append(spearmanr(sc, X.fwd_ex.values).statistic)
        return np.array(ics)
    ic_c = ic_ta()
    plac = []
    for k in range(50):
        mods = {y: gbt_fit(T, pd.Timestamp(f"{y}-01-01"), shuffle_seed=SEED + 100 * k + y)[0] for y in range(2022, 2027)}
        plac.append(float(np.nanmean(ic_for(mods))))
        if k % 10 == 9: print(f"placebo {k+1}/50 {time.time()-t0:.0f}s", flush=True)
    plac = np.array(plac)
    R["E4_ic"] = dict(mean=round(float(np.nanmean(ic_real)), 4), t=round(float(np.nanmean(ic_real) / (np.nanstd(ic_real, ddof=1) / np.sqrt(len(ic_real)))), 2),
                      n_dates=int(len(ic_real)), pos_share=round(float((ic_real > 0).mean()), 3),
                      placebo_mean=round(float(plac.mean()), 4), placebo_p95=round(float(np.quantile(plac, 0.95)), 4),
                      real_pct_vs_placebo=round(float((plac < np.nanmean(ic_real)).mean()), 3))
    R["CTA_ic"] = dict(mean=round(float(np.nanmean(ic_c)), 4), t=round(float(np.nanmean(ic_c) / (np.nanstd(ic_c, ddof=1) / np.sqrt(len(ic_c)))), 2), n_dates=int(len(ic_c)))
    # ---- DSR across the 6 trials
    trials = ["E1", "E2", "E3", "E4", "E5", "CTA"]
    srs = [float(R[t]["_active"].mean() / R[t]["_active"].std(ddof=1)) for t in trials]
    for t in trials:
        a = R[t]["_active"].values
        R[t]["dsr_N6"] = dsr(a, srs, 6); R[t]["dsr_N13806"] = dsr(a, srs, 6 + 13_800)
    # ---- pass bar
    for t in trials:
        o = R[t]; spl = o["splits"]
        P2 = all(v["strategy"] is not None and v["strategy"] > v["bench"] for v in spl.values())
        o["gates"] = dict(P1=bool(o["beats_pre_tax"] and o["beats_after_tax"]), P2=bool(P2), P3=bool(o["bootstrap_p"] < 0.05),
                          P4=bool(o["dsr_N6"]["dsr"] >= 0.95), P5=bool(o["sens_fee_0.9"]["beats"]))
        risk = (o["max_dd"] - o["bench"]["max_dd"] >= 0.15) and (o["sharpe"] >= o["bench"]["sharpe"]) and (o["bench"]["cagr"] - o["cagr"] <= 0.05)
        o["verdict"] = "PASS (paper-trade candidate)" if all(o["gates"].values()) else ("RISK-OVERLAY candidate" if risk else "DROP")
    for t in list(R):
        if isinstance(R[t], dict): R[t].pop("_active", None)
    tl = {t: R[t].pop("trade_log", None) for t in list(R) if isinstance(R[t], dict) and "trade_log" in R[t]}
    for t, L in tl.items():
        pd.DataFrame(L, columns=["time_utc", "asset", "side", "usd", "why", "st_gain", "lt_gain"]).to_csv(OUT / f"trades_{t}.csv", index=False)
    R["_meta"] = dict(runtime_s=round(time.time() - t0, 1), fee=FEE, fee_sens=FEE_SENS, slippage=dict(liq=SLIP_LIQ, mid=SLIP_MID, low=SLIP_LOW),
                      code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), log=log)
    (OUT / "results.json").write_text(json.dumps(R, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)))
    print("wrote", OUT / "results.json", f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--verify-prereg", action="store_true"); ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    if a.verify_prereg: sys.exit(0 if verify_prereg() else 1)
    if a.run: main_run()
