"""Book replay (plan 3, 5): one daily loop over the UTC calendar. At each day i: (1) orders decided at an earlier close
fill at the open of i if the asset has a real candle (else wait, up to FILL_WAIT_BARS bars after the decision, then
cancel); (2) cash accrues DTB3 (2-business-day lag); (3) the book is marked at the close of i; (4) the decision at the
close of i issues orders for i+1. Nothing at day i reads data dated after i (test ad).

Interpretations of the frozen text that the text does not pin down are marked 'INTERP-n' and listed in INTERPRETATIONS
for the Auditor."""
from __future__ import annotations
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as K

CRYPTO = ("BTC", "ETH", "SOL")
EPS = 1e-9

INTERPRETATIONS = {
    "INTERP-1": "Tranche accounting: a DERISK/REBUY episode owes min(4, 1+m-k) tranches; each close sells (buys) "
                "min(25% NAV x owed-not-fired, |E - target| x NAV); owed tranches are marked fired when the order is issued "
                "without a home-rule clip or gap deferral; a clipped or deferred step is re-tested at later closes.",
    "INTERP-2": "BTC home rules when n_T < k_T on a re-test close: band (a) is not allowed either, so no BTC is sold.",
    "INTERP-3": "Fill wait: an order decided at close t may fill at the first real open among t+1..t+3; else cancelled.",
    "INTERP-4": "7-day gap is checked against the planned fill day t+1; a blocked order is not issued and the episode "
                "re-tests (the target is kept). It also applies to the rotation BTC buy and the idle reversion buy.",
    "INTERP-5": "Rotation: an asset being rotated is excluded from that day's DERISK sale; the rotation BTC buy is skipped "
                "(proceeds stay cash) if DERISK sells BTC that day or the BTC gap blocks it. NaN z (no both-real candle) "
                "resets the 2-close counter.",
    "INTERP-6": "Idle reversion is not issued on a day another BTC buy order is issued; its counter then carries on.",
    "INTERP-7": "Secondary arm: B2 alt destinations are checked before the ETH/SOL rule.",
    "INTERP-8": "Settings change at a block boundary: the open episode is closed (episode memory reset); the idle and "
                "rotation counters carry on.",
    "INTERP-10": "B2: when more than K alts qualify with no separation >= 0.01, the tranche is not issued that close "
                 "(nothing moves); the alt rotation test uses the block's m (default arm m when B2 is at default).",
    "INTERP-9": "BTC-start sensitivities buy 100% BTC at the start-day open with no cost (like the benchmark).",
    "INTERP-11": "B-LEDGER trigger 'moves >= 0.15 in a day' is read as an absolute change |x_t - x_{t-1}| >= 0.15 of B or S "
                 "(either direction), not a relative change. Cancel-price timing (stated, not aligned): the 'cancelled if the close "
                 "is under the CANCEL price' rule is checked on the decision close (no bid is placed when that close is "
                 "under the invalidation price); it is not re-checked on the fill day's close, because the one-day limit "
                 "fills intraday at the rung and the fill day's close is not known at fill time.",
    "INTERP-12": "Delist close-out fee: the plan L63 close to cash at close[j] x 0.5 pays the ordinary 0.5% per-side cost "
                 "(K.COST) on top of the haircut: cash = units x close[j] x 0.5 x (1 - 0.005). Lambda is not added to the fill: "
                 "in this cost model lambda is not a per-fill cash cost; it enters J as (lambda/10000) x events/yr, and the "
                 "tagged close-out fill counts as one event like every other fill. Same rule in the books and in B-LEDGER.",
}


@dataclass
class Market:
    """Per-asset arrays on the calendar: open, close, real (volume > 0), mark (last real close carried; used only for
    marking a position, never as a signal), last_real (index of the last real candle <= i)."""
    cal: pd.DatetimeIndex
    open: dict
    close: dict
    real: dict
    mark: dict
    last_real: dict
    rf: np.ndarray            # daily cash growth for day i (DTB3 with its lag), already a per-day rate
    dv30: dict = field(default_factory=dict)

    @staticmethod
    def build(cal, candles: dict, dtb3: pd.Series | None):
        o, c, r, m, lr, dv = {}, {}, {}, {}, {}, {}
        for a, D in candles.items():
            Dd = D.reindex(cal)
            rl = (Dd["volume"].fillna(0) > 0).to_numpy()
            o[a] = np.where(rl, Dd["open"].to_numpy(float), np.nan)
            c[a] = np.where(rl, Dd["close"].to_numpy(float), np.nan)
            r[a] = rl
            m[a] = pd.Series(c[a]).ffill().to_numpy(float)
            idx = np.where(rl, np.arange(len(cal)), -1)
            lr[a] = np.maximum.accumulate(idx)
            dv[a] = pd.Series(np.where(rl, Dd["close"].to_numpy(float) * Dd["volume"].to_numpy(float), np.nan)).rolling(30, min_periods=1).mean().to_numpy()
        return Market(cal, o, c, r, m, lr, rates_from_dtb3(cal, dtb3), dv)


def rates_from_dtb3(cal, dtb3: pd.Series | None) -> np.ndarray:
    """Day i accrues the DTB3 rate published DTB3_LAG_BDAYS business days earlier, simple actual/365."""
    if dtb3 is None or len(dtb3) == 0:
        return np.zeros(len(cal))
    s = dtb3.copy()
    s.index = pd.DatetimeIndex(s.index) + pd.offsets.BDay(K.DTB3_LAG_BDAYS)
    s = s[~s.index.duplicated(keep="last")]
    v = s.reindex(cal.union(s.index)).ffill().reindex(cal).fillna(0.0).to_numpy(float)
    return v / 100.0 / 365.0


@dataclass
class Settings:
    top: str = "Ta_k2"
    bot: str = "Ba_k2"
    h: int = 1
    b2: tuple | None = None          # (m, K) for the secondary arm
    drop: tuple = ()                 # voters forced off (S-3: ("V5T", "V5B"))

    def subsets(self):
        ts, kt = self.top.rsplit("_k", 1); bs, kb = self.bot.rsplit("_k", 1)
        T = tuple(v for v in K.TOP_SUBSETS[ts] if v not in self.drop)
        B = tuple(v for v in K.BOT_SUBSETS[bs] if v not in self.drop)
        return T, int(kt), B, int(kb)

    def key(self):
        return (self.top, self.bot, self.h, self.b2, self.drop)


@dataclass
class Order:
    asset: str
    side: str                # "buy" / "sell"
    amount: float            # buy: dollars; sell: units
    decided: int
    tag: str = ""
    then_buy: str | None = None   # rotation: buy this asset with the sale proceeds at the same open


@dataclass
class Book:
    cash: float
    units: dict
    mode: str | None = None
    E0: float = 0.0
    m: int = 0
    fired: int = 0
    ero_open: bool = False
    cosign_ok: bool = False
    idle: int = 0
    rot: dict = field(default_factory=dict)
    last_fill: dict = field(default_factory=dict)
    pending: list = field(default_factory=list)


@dataclass
class Result:
    cal: pd.DatetimeIndex
    i0: int
    i_end: int
    nav: np.ndarray
    fills: list
    decisions: list
    weights: list


def home_rule(w0: float, w1_target: float, nT: int, kT: int, sT: int, h: int, ero: bool, b: float = K.HOME_B):
    """BTC post-trade weight allowed by the home bands (plan 5; test aa). Returns (w1, clipped)."""
    w1_target = max(0.0, w1_target)
    if w1_target >= w0 - EPS:
        return w0, False
    need_b = min(kT + h, sT)
    a_ok = nT >= kT
    b_ok = a_ok and nT >= need_b
    c_ok = b_ok and ero
    if w1_target >= b - EPS:
        allowed = a_ok
    elif w1_target > EPS:
        allowed = b_ok
    else:
        allowed = c_ok
    if allowed:
        return w1_target, False
    if not a_ok:                                   # INTERP-2
        return w0, True
    floor = 0.0 if c_ok else (K.TRANCHE if b_ok else b)
    w1 = max(w1_target, min(w0, floor))
    return w1, w1 > w1_target + EPS


def destination(i, V, assets_ok, b2_pick=None):
    """REBUY tranche destination: B2 alts (secondary, INTERP-7), else ETH/SOL by z (tie -> ETH), else BTC."""
    if b2_pick:
        return b2_pick
    q = {}
    for a in ("ETH", "SOL"):
        if a in assets_ok and a in V.ratio:
            el, br, z = V.ratio[a]
            if el[i] and br[i] and np.isfinite(z[i]) and z[i] > 0:
                q[a] = z[i]
    if not q:
        return ["BTC"]
    if len(q) == 2:
        return ["ETH"] if q["ETH"] >= q["SOL"] else ["SOL"]
    return [next(iter(q))]


def sell_order_assets(i, V, alts):
    """alts, then the lower-z of SOL/ETH first (tie -> SOL), then BTC (BTC handled separately by the home rules)."""
    zs = {}
    for a in ("SOL", "ETH"):
        z = V.ratio[a][2][i] if a in V.ratio else np.nan
        zs[a] = z if np.isfinite(z) else np.inf
    pair = sorted(("SOL", "ETH"), key=lambda a: (zs[a], 0 if a == "SOL" else 1))
    return list(alts) + pair


class Engine:
    def __init__(self, mkt: Market, V, assets=CRYPTO, cost=K.COST, secondary=None):
        self.mkt, self.V, self.assets, self.cost = mkt, V, tuple(assets), cost
        self.sec = secondary          # secondary-arm helper (alts); None for the primary arm

    # ---------------------------------------------------------------- one replay
    def run(self, schedule, i0, i_end, start="cash", fill_at="open", log_decisions=True) -> Result:
        """schedule: [(first decision index, Settings)], sorted. start: 'cash' (NAV 10000.0, units 0) or 'btc'."""
        mk = self.mkt
        all_assets = list(self.assets) + (list(self.sec.alts) if self.sec else [])
        bk = Book(cash=K.START_NAV, units={a: 0.0 for a in all_assets})
        if start == "btc":                                       # INTERP-9
            p = mk.open["BTC"][i0] if np.isfinite(mk.open["BTC"][i0]) else mk.mark["BTC"][i0]
            bk.units["BTC"], bk.cash = K.START_NAV / p, 0.0
        nav = np.full(i_end - i0 + 1, np.nan)
        fills, decs, wts = [], [], []
        cur = None
        si = 0
        for i in range(i0, i_end + 1):
            self._fill(bk, i, fills, fill_at)
            bk.cash *= (1.0 + mk.rf[i])
            self._delist(bk, i, fills)
            nv, vals = self._mark(bk, i)
            nav[i - i0] = nv
            wts.append({a: v / nv for a, v in vals.items()} if nv > 0 else {})
            while si + 1 < len(schedule) and schedule[si + 1][0] <= i:
                si += 1
            st = schedule[si][1]
            if cur is not None and st.key() != cur.key():         # INTERP-8
                bk.mode = None
            cur = st
            d = self._decide(bk, i, st, nv, vals)
            if i == i_end:                                        # orders decided at the last close are not filled
                bk.pending = []
            if log_decisions:
                decs.append(d)
        return Result(mk.cal, i0, i_end, nav, fills, decs, wts)

    # ---------------------------------------------------------------- fills
    def _px(self, a, i, fill_at):
        return self.mkt.open[a][i] if fill_at == "open" else self.mkt.close[a][i]

    def _fill(self, bk, i, fills, fill_at):
        keep = []
        sells = [o for o in bk.pending if o.side == "sell"]
        buys = [o for o in bk.pending if o.side == "buy"]
        for o in sells + buys:
            if not self.mkt.real[o.asset][i]:
                if i - o.decided < K.FILL_WAIT_BARS:
                    keep.append(o)
                continue
            px = self._px(o.asset, i, fill_at)
            if o.side == "sell":
                u = min(o.amount, bk.units[o.asset])
                if u <= EPS:
                    continue
                proceeds = u * px * (1 - self.cost)
                bk.units[o.asset] -= u
                bk.cash += proceeds
                fills.append(dict(i=i, asset=o.asset, side="sell", units=u, price=px, value=u * px, tag=o.tag))
                bk.last_fill[o.asset] = i
                if o.then_buy and self.mkt.real[o.then_buy][i]:          # second order of a rotation, same open
                    b = o.then_buy
                    pb = self._px(b, i, fill_at)
                    ub = proceeds * (1 - self.cost) / pb
                    bk.units[b] += ub
                    bk.cash -= proceeds
                    fills.append(dict(i=i, asset=b, side="buy", units=ub, price=pb, value=proceeds, tag="rotation_buy"))
                    bk.last_fill[b] = i
            else:
                dollars = min(o.amount, bk.cash)
                if dollars <= EPS:
                    continue
                u = dollars * (1 - self.cost) / px
                bk.units[o.asset] += u
                bk.cash -= dollars
                fills.append(dict(i=i, asset=o.asset, side="buy", units=u, price=px, value=dollars, tag=o.tag))
                bk.last_fill[o.asset] = i
                if o.tag == "idle":
                    bk.idle = 0
        bk.pending = keep

    # ---------------------------------------------------------------- delisting (plan L63, test i)
    def _delist(self, bk, i, fills):
        """At the close of the 3rd missing bar after the last real candle j of a delisted alt, close the position to
        cash at close[j] x 0.5 less the ordinary cost (INTERP-12) with a tagged fill; drop any pending order in that asset. No units remain."""
        if not self.sec:
            return
        from .secondary import delist_close
        for a in self.sec.alts:
            u = bk.units.get(a, 0.0)
            if u <= EPS or not self.sec.haircut(a, i):
                continue
            j = self.sec.last_real_index(a)
            px = float(self.mkt.close[a][j])
            cash = delist_close(u, px, self.cost)          # INTERP-12
            bk.units[a] = 0.0
            bk.cash += cash
            fills.append(dict(i=i, asset=a, side="sell", units=u, price=px * (1 - K.DELIST_HAIRCUT), value=cash,
                              tag=K.DELIST_TAG, last_real_index=int(j)))
            bk.pending = [o for o in bk.pending if o.asset != a and getattr(o, "then_buy", None) != a]

    # ---------------------------------------------------------------- marking
    def _mark(self, bk, i):
        vals = {}
        for a, u in bk.units.items():
            if u <= 0:
                continue
            v = u * self.mkt.mark[a][i]
            vals[a] = v if np.isfinite(v) else 0.0
        return bk.cash + sum(vals.values()), vals

    # ---------------------------------------------------------------- decision at the close of i
    def _gap_ok(self, bk, a, i):
        lf = bk.last_fill.get(a)
        return lf is None or (i + 1) - lf >= K.SAME_ASSET_GAP_DAYS

    def _decide(self, bk, i, st: Settings, nav, vals):
        V = self.V
        T, kT, B, kB = st.subsets()
        nT = int(sum(bool(V.votes[v][i]) for v in T))
        nB = int(sum(bool(V.votes[v][i]) for v in B))
        ero = bool(V.ero[i])
        w = {a: v / nav for a, v in vals.items()} if nav > 0 else {}
        E = sum(w.values())
        orders = []
        d = dict(i=i, nT=nT, nB=nB, ero=ero, mode_in=bk.mode)
        busy = {o.asset for o in bk.pending}

        # rotation (ETH/SOL; alts in the secondary arm)
        rotating = set()
        for a in ("ETH", "SOL"):
            if a not in V.ratio or a not in self.assets:
                continue
            _el, br, z = V.ratio[a]
            if br[i] and np.isfinite(z[i]) and z[i] <= 0:
                bk.rot[a] = bk.rot.get(a, 0) + 1
            else:
                bk.rot[a] = 0
            if bk.units[a] > EPS and bk.rot[a] >= K.ROTATE_CLOSES and a not in busy and self._gap_ok(bk, a, i):
                rotating.add(a)
        if self.sec:
            rotating |= self.sec.rotations(bk, i, busy, self._gap_ok, st.b2[0] if st.b2 else K.B2_OPTIONS[K.B2_DEFAULT][0])

        # episodes (trim beats buy)
        if E >= 1 - EPS and bk.mode == "REBUY":
            bk.mode = None
        if E <= EPS and bk.mode == "DERISK":
            bk.mode = None
        trim = nT >= kT
        if trim and bk.mode != "DERISK":
            bk.mode, bk.E0, bk.m, bk.fired = "DERISK", E, nT, 0
        elif bk.mode == "DERISK":
            bk.m = max(bk.m, nT)
        if not trim and E < 1 - EPS and nB >= kB and bk.mode != "REBUY":
            bk.mode, bk.E0, bk.m, bk.fired, bk.ero_open, bk.cosign_ok = "REBUY", E, nB, 0, ero, False
        elif bk.mode == "REBUY":
            bk.m = max(bk.m, nB)

        btc_sold = False
        btc_bought = False
        if bk.mode == "DERISK":
            owed = min(4, 1 + bk.m - kT)
            target = max(0.0, bk.E0 - K.TRANCHE * owed)
            if bk.fired < owed and E > target + EPS:
                amt = min(K.TRANCHE * (owed - bk.fired) * nav, (E - target) * nav)
                short = False
                alts = [a for a in (self.sec.alts if self.sec else ()) if vals.get(a, 0) > 0]
                for a in sell_order_assets(i, V, alts):
                    if amt <= EPS:
                        break
                    v = vals.get(a, 0.0)
                    if v <= EPS or a in rotating:
                        continue
                    if a in busy or not self._gap_ok(bk, a, i):
                        short = True
                        continue
                    x = min(v, amt)
                    orders.append(Order(a, "sell", bk.units[a] * x / v, i, "derisk"))
                    amt -= x
                if amt > EPS and vals.get("BTC", 0) > EPS:
                    w0 = w.get("BTC", 0.0)
                    w1, clipped = home_rule(w0, w0 - amt / nav, nT, kT, len(T), st.h, ero)
                    short |= clipped
                    x = (w0 - w1) * nav
                    if x > EPS:
                        if "BTC" in busy or not self._gap_ok(bk, "BTC", i):
                            short = True
                        else:
                            orders.append(Order("BTC", "sell", bk.units["BTC"] * x / vals["BTC"], i, "derisk"))
                            btc_sold = True
                if not short:
                    bk.fired = owed
            elif E <= target + EPS:
                bk.fired = owed
        elif bk.mode == "REBUY":
            owed = min(4, 1 + bk.m - kB)
            target = min(1.0, bk.E0 + K.TRANCHE * owed)
            if bk.fired < owed and E < target - EPS:
                if bk.ero_open and bk.fired == 0 and not bk.cosign_ok:
                    bk.cosign_ok = bool(V.cosign[i])
                if not (bk.ero_open and bk.fired == 0 and not bk.cosign_ok):
                    amt = min(K.TRANCHE * (owed - bk.fired) * nav, (target - E) * nav, bk.cash)
                    pick = self.sec.b2_pick(i, st.b2) if (self.sec and st.b2) else None
                    dest = destination(i, V, self.assets, pick)
                    if dest == ["__HOLD__"]:
                        dest = []
                    if amt > EPS and dest and all(a not in busy and self._gap_ok(bk, a, i) for a in dest):
                        for a in dest:
                            share = amt / len(dest)
                            if self.sec and a in self.sec.alts:
                                share *= self.sec.size_mult(a, i)
                            orders.append(Order(a, "buy", share, i, "rebuy"))
                            btc_bought |= a == "BTC"
                        bk.fired = owed
            elif E >= target - EPS:
                bk.fired = owed

        for a in rotating:
            tb = None if (btc_sold or "BTC" in busy or not self._gap_ok(bk, "BTC", i)) else "BTC"
            orders.append(Order(a, "sell", bk.units[a], i, "rotation", then_buy=tb))
            btc_bought |= tb is not None

        # idle reversion (h >= 1)
        quiet = nT == 0 and not ero
        cash_w = bk.cash / nav if nav > 0 else 0.0
        if st.h >= 1:
            bk.idle = bk.idle + 1 if (quiet and cash_w > EPS) else 0
            if bk.idle >= K.IDLE_QUIET_CLOSES and not btc_bought and not btc_sold and "BTC" not in busy \
                    and not any(o.tag == "idle" for o in bk.pending) and self._gap_ok(bk, "BTC", i):
                if bk.mode == "DERISK":
                    bk.mode = None
                orders.append(Order("BTC", "buy", min(K.TRANCHE * nav, bk.cash), i, "idle"))
        else:
            bk.idle = 0

        bk.pending.extend(orders)
        d.update(mode_out=bk.mode, idle=bk.idle, orders=[(o.asset, o.side, round(o.amount, 12), o.tag) for o in orders])
        return d
