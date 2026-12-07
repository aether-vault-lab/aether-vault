"""Peers on the same OOS days (plan 7): BTC / ETH / SOL buy-and-hold, cash (DTB3), the hindsight static mix
(NON-TRADABLE REFERENCE) and B-LEDGER (replay definition, buy-only, report-only; frozen pure copies only)."""
from __future__ import annotations
import itertools

import numpy as np
import pandas as pd

from . import config as K
from .secondary import delist_due, delist_close
from . import pure_blocks as PB


def buy_hold(mkt, asset, i_start, i_end) -> np.ndarray:
    """100% asset at the open of i_start, no costs (the benchmark convention); marked at closes."""
    p0 = mkt.open[asset][i_start]
    return K.START_NAV * mkt.mark[asset][i_start:i_end + 1] / p0


def cash(mkt, i_start, i_end) -> np.ndarray:
    return K.START_NAV * np.cumprod(1.0 + mkt.rf[i_start:i_end + 1])


def static_mix(mkt, i_start, i_end, sol_from: int, cost=K.COST):
    """Best constant BTC/ETH/SOL/USD weights in 25% steps (SOL 0 before sol_from), monthly rebalance, chosen on the
    OOS path itself: NON-TRADABLE REFERENCE, never a peer for selection, N or claim."""
    best = None
    grid = [w for w in itertools.product(range(5), repeat=3) if sum(w) <= 4]
    for wb, we, ws in grid:
        nav = _mix_path(mkt, i_start, i_end, (wb / 4, we / 4, ws / 4), sol_from, cost)
        g = np.log(nav[-1] / nav[0])
        if best is None or g > best[0]:
            best = (g, (wb / 4, we / 4, ws / 4), nav)
    return best[1], best[2]


def _mix_path(mkt, i0, i1, w, sol_from, cost):
    assets = ("BTC", "ETH", "SOL")
    units = {a: 0.0 for a in assets}; c = K.START_NAV
    nav = np.empty(i1 - i0 + 1)
    for i in range(i0, i1 + 1):
        c *= 1 + mkt.rf[i]
        if i == i0 or mkt.cal[i].day == 1:
            tw = dict(zip(assets, w))
            if i < sol_from:
                tw["BTC"] += tw["SOL"]; tw["SOL"] = 0.0
            v = c + sum(units[a] * mkt.open[a][i] for a in assets if units[a] > 0)
            for a in assets:
                px = mkt.open[a][i]
                if not np.isfinite(px):
                    continue
                cur = units[a] * px; tgt = tw[a] * v
                if tgt > cur:
                    units[a] += (tgt - cur) * (1 - cost) / px; c -= tgt - cur
                elif tgt < cur:
                    units[a] -= (cur - tgt) / px; c += (cur - tgt) * (1 - cost)
        nav[i - i0] = c + sum(units[a] * mkt.mark[a][i] for a in assets if units[a] > 0)
    return nav


# ------------------------------------------------------------------ B-LEDGER
class CoinView:
    """Per-coin arrays on the calendar, computed once from the pinned candles with the frozen functions' rules
    (identity-tested against ma200_level / ma200w_level / confirmed_swings on fixtures)."""

    def __init__(self, cal, D: pd.DataFrame, Fbtc):
        self.D = D
        real = D[D["volume"].fillna(0) > 0]
        F = PB.score_frame(D, Fbtc)
        rx = lambda s: s.reindex(cal).to_numpy(float)
        self.B, self.S = rx(F["B"]) if len(F) else np.full(len(cal), np.nan), rx(F["S"]) if len(F) else np.full(len(cal), np.nan)
        self.bcount = rx(F["bcount"]) if len(F) else np.zeros(len(cal))
        self.atr_pct = rx(F["atr14_pct"]) if len(F) else np.full(len(cal), np.nan)
        St = PB.daily_stats(real) if len(real) else pd.DataFrame(columns=["ma200"])
        self.ma200 = rx(St["ma200"]) if len(St) else np.full(len(cal), np.nan)
        self.close = rx(D["close"]); self.low = rx(D["low"])
        self.realmask = (D["volume"].fillna(0) > 0).reindex(cal, fill_value=False).to_numpy(bool)
        wk = D["close"].dropna().resample("W-SUN").last().dropna()
        sma = wk.rolling(200, min_periods=200).mean()
        self.ma200w = sma.reindex(cal.union(sma.index)).ffill().reindex(cal).to_numpy(float)
        lr = np.where(self.realmask, np.arange(len(cal)), -1)
        self.last_real = np.maximum.accumulate(lr)


def b_ledger(cal, coins: dict, members: dict, i_start, i_end, cost=K.COST, start_cash=20000.0, delist_idx=None):
    """Buy-only replay: trigger (B or S crosses up through 0.40 / 0.50, or moves >= 0.15 in a day [INTERP-11: absolute
    move], or replay-held with B or S >= 0.40) and buy_rungs non-empty (B >= 0.50 and bcount >= 2) and cash_weight > 0;
    pile = free cash; allocate_buy_rungs (tier Low); one-day limits fill at the rung if the next low <= rung; no bids
    when the decision close is under the cancel price (INTERP-11); hold forever; cash 0%; a delisted coin is closed to
    cash at its last real close x 0.5 at the close of the 3rd missing bar (tagged fill)."""
    units = {a: 0.0 for a in coins}
    cashv = start_cash
    nav = np.empty(i_end - i_start + 1)
    orders = []
    fills = []
    for i in range(i_start, i_end + 1):
        # fills of yesterday's one-day limits
        for a, px, usd in orders:
            cv = coins[a]
            if cv.realmask[i] and np.isfinite(cv.low[i]) and cv.low[i] <= px and cashv >= usd - 1e-9:
                units[a] += usd * (1 - cost) / px; cashv -= usd
                fills.append(dict(i=i, asset=a, price=px, value=usd))
        orders = []
        # delisted coins: closed to cash at the last real close x 0.5 at the close of the 3rd missing bar (plan L63)
        for a, u in units.items():
            if u > 0 and delist_due(delist_idx, a, i):
                j = delist_idx[a]
                px = float(coins[a].close[j])
                c = delist_close(u, px, cost)          # INTERP-12
                units[a] = 0.0
                cashv += c
                fills.append(dict(i=i, asset=a, price=px * (1 - K.DELIST_HAIRCUT), value=c, tag=K.DELIST_TAG,
                                  last_real_index=int(j)))
        v = cashv
        for a, u in units.items():
            if u > 0:
                cv = coins[a]
                mk = cv.close[cv.last_real[i]] if cv.last_real[i] >= 0 else 0.0
                v += u * mk
        nav[i - i_start] = v
        if i == i_end:
            break
        day = cal[i]
        mem = members.get(day, set())
        cards = []
        for a in mem:
            cv = coins.get(a)
            if cv is None or not cv.realmask[i]:
                continue
            B, S = cv.B[i], cv.S[i]
            Bp, Sp = (cv.B[i - 1], cv.S[i - 1]) if i > 0 else (np.nan, np.nan)
            up = lambda x, xp, th: np.isfinite(x) and np.isfinite(xp) and xp < th <= x
            trig = any(up(x, xp, th) for x, xp in ((B, Bp), (S, Sp)) for th in (0.40, 0.50)) \
                or any(np.isfinite(x) and np.isfinite(xp) and abs(x - xp) >= 0.15 for x, xp in ((B, Bp), (S, Sp))) \
                or (units[a] > 0 and ((np.isfinite(B) and B >= 0.40) or (np.isfinite(S) and S >= 0.40)))
            if not trig or not (np.isfinite(B) and B >= 0.50 and cv.bcount[i] >= 2):
                continue
            Dt = cv.D.loc[:day]
            P = cv.close[i]
            atr = cv.atr_pct[i] * P if np.isfinite(cv.atr_pct[i]) else None
            ath_high = float(Dt["high"].max()) if Dt["high"].notna().any() else None
            ma200 = cv.ma200[i] if np.isfinite(cv.ma200[i]) else None
            ma200w = cv.ma200w[i] if np.isfinite(cv.ma200w[i]) else None
            cands = PB.build_candidates(Dt, day, P, "buy", ma200, ma200w, ath_high)
            rungs = PB.pick_rungs(cands, P, atr, "buy")
            if not rungs:
                continue
            sw = PB.confirmed_swings(Dt, day, "low")
            inv = PB.invalidation_price(rungs, sw[-1][1] if sw else None, atr)
            if inv is not None and P < inv:
                continue
            card = dict(asset=a, buy_rungs=rungs, tier="Low", B=float(B))
            if PB.cash_weight(card) > 0:
                cards.append(card)
        if cards:
            PB.allocate_buy_rungs(cards, cashv)
            for c in cards:
                for al in c.get("buy_alloc", []):
                    if al["committed"] > 0:
                        orders.append((c["asset"], float(al["rung"]["price"]), float(al["committed"])))
    return nav, fills
