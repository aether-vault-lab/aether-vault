"""Books (plan 3.3, 4.1, 4A, 9.1, 9.13): targets decided after the close of t, filled at the t+FILL_LAG open on a real candle.
Every segment starts flat at 100% BTC with no carried state (W-2). Pre-tax only. NAV in USD and in BTC units."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import constants as K
from .signals import ramp

MAX_WAIT = 3


# ---------------------------------------------------------------- BTC level engine
def run_levels(target, opn, close, rf, cost, lag=2, dates=None):
    """target[i] = BTC exposure decided after close i. Executed at open i+lag (if no real candle: wait up to 3 bars, then
    cancel; a newer decision replaces a pending one). Returns dict(nav USD, units BTC-equivalent, E, fills)."""
    n = len(target); u = 1.0 / close[0]; c = 0.0; held = 1.0
    nav = np.empty(n); E = np.empty(n); fills = []
    pend, pend_age = None, 0
    for i in range(n):
        if i > 0:
            c *= 1.0 + rf[i]
        j = i - lag
        if j >= 0 and target[j] != (pend if pend is not None else held):
            pend, pend_age = target[j], 0
        if pend is not None:
            o = opn[i]
            if np.isfinite(o) and o > 0:
                V = u * o + c; want = pend * V / o; du = want - u
                if du > 0:
                    du = max(0.0, min(du, c / (o * (1 + cost))))
                    c -= du * o * (1 + cost)
                elif du < 0:
                    c += -du * o * (1 - cost)
                if abs(du) > 0:
                    fills.append(dict(date=dates[i] if dates is not None else i, side="buy" if du > 0 else "sell", units=abs(du), price=o))
                u += du; held = pend; pend = None
            else:
                pend_age += 1
                if pend_age >= MAX_WAIT:
                    pend = None
        px = close[i] if np.isfinite(close[i]) else nav[i - 1] if i else 1.0
        nav[i] = u * px + c
        E[i] = u * px / nav[i] if nav[i] > 0 else 0.0
    units = nav * close[0] / pd.Series(close).ffill().to_numpy()      # BTC units per 1 BTC at the segment start
    return dict(nav=nav, units=units, E=E, fills=fills)


def p_btc_targets(k_top, k_bot, state, p, close=None, up_event=None, votes=None):
    """P-BTC (plan 3.3) with the buy-back rule p['BUYBACK'] in {'backstop' (a), 'reversal' (b), 'levels' (c)} (plan 9.13)."""
    n = len(k_top); tgt = np.ones(n); cur = 1.0; prev_state = 0; E_hi = E_lo = 1.0
    last_sell = None; first_sell_high = None; lv_half = False
    run_high = -np.inf
    for i in range(n):
        if close is not None and np.isfinite(close[i]):
            run_high = max(run_high, close[i])
        s = state[i]
        if s == 1 and prev_state != 1:
            E_hi = cur
        if s == -1 and prev_state != -1:
            E_lo = cur
        new = cur
        if s == 1:
            new = min(cur, E_hi * (1 - float(ramp(k_top[i], 4))))
        elif p["BUYBACK"] == "backstop" and s == -1:
            new = max(cur, E_lo + float(ramp(k_bot[i], 3)) * (1 - E_lo))
        elif p["BUYBACK"] == "reversal" and cur < 1 and up_event is not None and up_event[i] and (votes["B-VAL"][i] or votes["B-LEV"][i]):
            new = 1.0
        elif p["BUYBACK"] == "levels" and cur < 1 and first_sell_high is not None and np.isfinite(close[i]):
            if close[i] <= 0.40 * first_sell_high:
                new = 1.0
            elif close[i] <= 0.50 * first_sell_high and not lv_half:
                new = max(cur, cur + 0.5 * (1 - cur)); lv_half = True
        if new < cur and cur >= 1.0:
            first_sell_high = run_high; lv_half = False
            last_sell = i                       # backstop clock: DECISION day of the exit episode's FIRST sell (plan 3.3, 9.13 a)
        # backstop: anything still out BACKSTOP days after the episode's first sell decision goes back to 100% BTC
        # (not while a top episode is in force; partial buy-backs and later sells do not reset the clock)
        if s != 1 and new < 1 and last_sell is not None and i - last_sell >= p["BACKSTOP"]:
            new = 1.0
        if new >= 1.0:
            first_sell_high = None; last_sell = None
        cur = new; tgt[i] = cur; prev_state = s
    return tgt


def e0_targets(votes, p):
    """E0-BTC: sell 1/3 of the current holding when T-VAL turns on; buy back all when B-VAL turns on or at the backstop."""
    tv, bv = votes["T-VAL"], votes["B-VAL"]; n = len(tv); tgt = np.ones(n); cur = 1.0; last_sell = None
    for i in range(n):
        if tv[i] and (i == 0 or not tv[i - 1]):
            if cur >= 1.0:
                last_sell = i                   # backstop clock from the decision day of the episode's first sell
            cur = cur * (2 / 3)                 # sell 1/3 of the CURRENT holding per T-VAL rising edge (multiplicative)
        elif cur < 1 and bv[i] and (i == 0 or not bv[i - 1]):
            cur = 1.0; last_sell = None
        elif cur < 1 and last_sell is not None and i - last_sell >= p["BACKSTOP"]:
            cur = 1.0; last_sell = None
        tgt[i] = cur
    return tgt


def e2_targets(ptgt, close):
    """E2-BTC (report-only): P-BTC sells; re-entry to 1 only on a new running close ATH; no backstop."""
    c = pd.Series(close).ffill().to_numpy(); run = np.fmax.accumulate(np.nan_to_num(c, nan=-np.inf))
    out = np.ones(len(ptgt)); cur = 1.0
    for i in range(len(ptgt)):
        if i > 0 and ptgt[i] < ptgt[i - 1]:
            cur = min(cur, cur * ptgt[i] / ptgt[i - 1])
        elif cur < 1 and i > 0 and c[i] >= run[i] and c[i] > run[i - 1]:
            cur = 1.0
        out[i] = cur
    return out


# ---------------------------------------------------------------- P-ALT sleeves (BTC units)
def sleeve_targets(k_buy, k_sell, n, denom, live):
    """Coin weight w in a BTC<->coin sleeve (plan 4.1): sells take precedence; one ramp; exposure steps only within episodes."""
    T = len(k_buy); w = np.zeros(T); cur = 0.0; buy_ep = sell_ep = False; w_lo = w_hi = 0.0
    for i in range(T):
        if not live[i]:
            w[i] = cur; continue
        if sell_ep and k_sell[i] == 0:
            sell_ep = False
        if buy_ep and k_buy[i] == 0:
            buy_ep = False
        if not sell_ep and k_sell[i] >= 2:
            sell_ep, buy_ep, w_hi = True, False, cur
        elif not sell_ep and not buy_ep and k_buy[i] >= 2 and k_sell[i] <= 1:
            buy_ep, w_lo = True, cur
        if sell_ep:
            cur = min(cur, w_hi * (1 - float(ramp(k_sell[i], n, denom))))
        elif buy_ep:
            cur = max(cur, w_lo + float(ramp(k_buy[i], n, denom)) * (1 - w_lo))
        w[i] = cur
    return w


def run_sleeve(w, c_open, c_close, b_open, b_close, cost, lag=2, dates=None):
    """BTC-unit sleeve value (starts 1 BTC). Fills at the t+lag open when both coin and BTC candles are real.
    Delist (WM B17/B18): 3 consecutive missing coin candles while holding -> exit at 50% of the last real ratio, sleeve frozen."""
    T = len(w); b, q = 1.0, 0.0; held = 0.0; V = np.empty(T); fills = []; last_ratio = np.nan; miss = 0; dead = False
    for i in range(T):
        r_close = c_close[i] / b_close[i] if np.isfinite(c_close[i]) and np.isfinite(b_close[i]) else np.nan
        if np.isfinite(r_close):
            last_ratio, miss = r_close, 0
        else:
            miss += 1
        if not dead and q > 0 and miss >= 3:
            b += q * 0.5 * last_ratio; q = 0.0; dead = True
            fills.append(dict(date=dates[i] if dates is not None else i, side="sell", units=0.0, price=0.5 * last_ratio, delist=True))
        j = i - lag
        if not dead and j >= 0 and w[j] != held and np.isfinite(c_open[i]) and np.isfinite(b_open[i]) and c_open[i] > 0:
            ro = c_open[i] / b_open[i]; val = b + q * ro; want_q = w[j] * val / ro; dq = want_q - q
            if dq > 0:
                b -= dq * ro * (1 + 2 * cost)
            else:
                b += -dq * ro * (1 - 2 * cost)
            fills.append(dict(date=dates[i] if dates is not None else i, side="buy" if dq > 0 else "sell", units=abs(dq), price=ro))
            q += dq; held = w[j]
        V[i] = b + q * (last_ratio if np.isfinite(last_ratio) else 0.0)
    return dict(V=V, fills=fills, dead=dead)


def pool(sleeves: dict, live: dict):
    """Equal-weight mean of live sleeves' daily log returns (plan 8.2). Returns (pooled log returns, contribution per coin)."""
    syms = sorted(sleeves)
    if not syms:
        return np.zeros(0), {}
    LR = np.vstack([np.r_[0.0, np.diff(np.log(np.maximum(sleeves[s]["V"], 1e-300)))] for s in syms])
    M = np.vstack([np.r_[False, live[s][1:] & live[s][:-1]] for s in syms])
    cnt = M.sum(0)
    pooled = np.where(cnt > 0, (LR * M).sum(0) / np.where(cnt > 0, cnt, 1), 0.0)
    contrib = {s: float(((LR[i] * M[i]) / np.where(cnt > 0, cnt, 1)).sum()) for i, s in enumerate(syms)}
    return pooled, contrib


# ---------------------------------------------------------------- RC (relative choice)
def run_rc(cal, btc_open, btc_close, score_btc, coins: dict, rf, p, dates=None, destinations=None, rng=None, vol_bins=None):
    """RC (plan 4A): assets BTC, cash and eligible coins; pick = argmax score (ties BTC, then cash, then equal coins);
    each holding i moves min(1, gap) * w_i when gap >= h; both legs at the same t+lag open; delist -> BTC.
    coins: sym -> dict(open, close, score, eligible). `destinations` (placebo replay) overrides picks."""
    T = len(cal); syms = sorted(coins); A = ["BTC", "CASH"] + syms; ix = {a: i for i, a in enumerate(A)}
    units = np.zeros(len(A)); units[0] = 1.0 / btc_close[0]; cash = 0.0
    opens = np.vstack([btc_open, np.ones(T)] + [coins[s]["open"] for s in syms])
    closes = np.vstack([pd.Series(btc_close).ffill().to_numpy(), np.ones(T)] + [pd.Series(coins[s]["close"]).ffill().fillna(0.0).to_numpy() for s in syms])
    real = np.vstack([np.isfinite(btc_open), np.ones(T, bool)] + [np.isfinite(coins[s]["close"]) for s in syms])
    SC = np.full((len(A), T), -np.inf); SC[0] = score_btc; SC[1] = 0.0
    for a, s in enumerate(syms, start=2):
        ok = np.asarray(coins[s]["eligible"], bool) & real[a]
        SC[a, ok] = np.asarray(coins[s]["score"], float)[ok]
    nav = np.empty(T); wbtc = np.empty(T); moves = []; fills = []; pending = []; miss = np.zeros(len(A), int)
    cost = p["COST"]; lag = p["FILL_LAG"]
    for i in range(T):
        if i > 0:
            cash *= 1.0 + rf[i]
        miss = np.where(real[:, i], 0, miss + 1)
        # delist: 3 missing candles while held -> BTC (50% haircut), at the next BTC open
        for a in range(2, len(A)):
            if units[a] > 0 and miss[a] >= 3:
                val = units[a] * closes[a, i] * 0.5
                fills.append(dict(date=dates[i] if dates is not None else i, asset=A[a], side="sell", units=units[a], price=closes[a, i] * 0.5, taxable=True, delist=True))
                units[a] = 0.0; cash += val
                pending.append(dict(due=i, src=1, dst=[0], frac=None, amount=val, delist=A[a], tries=0))
        # execute due orders
        keep = []
        for o in pending:
            if o["due"] > i:
                keep.append(o); continue
            s_ok = o["src"] == 1 or (np.isfinite(opens[o["src"], i]) and real[o["src"], i])
            d_ok = all(np.isfinite(opens[d, i]) and real[d, i] for d in o["dst"])
            if not s_ok:
                o["tries"] += 1
                if o["tries"] <= MAX_WAIT:
                    o["due"] = i + 1; keep.append(o)
                continue
            if o.get("amount") is not None:
                val = min(o["amount"], cash); cash -= val
            else:
                su = units[o["src"]] * o["frac"]
                if o["src"] == 1:
                    val = min(cash, cash * o["frac"]); cash -= val
                else:
                    val = su * opens[o["src"], i] * (1 - cost); units[o["src"]] -= su
                    fills.append(dict(date=dates[i] if dates is not None else i, asset=A[o["src"]], side="sell", units=su, price=opens[o["src"], i], taxable=True))
            if not d_ok:
                cash += val
                o2 = dict(due=i + 1, src=1, dst=o["dst"], frac=None, amount=val, tries=o["tries"] + 1)
                if o2["tries"] <= MAX_WAIT:
                    keep.append(o2)
                continue
            share = val / len(o["dst"])
            for d in o["dst"]:
                if d == 1:
                    cash += share
                else:
                    bu = share * (1 - cost) / opens[d, i]; units[d] += bu
                    fills.append(dict(date=dates[i] if dates is not None else i, asset=A[d], side="buy", units=bu, price=opens[d, i], taxable=False))
        pending = keep
        # value at close
        vals = units * closes[:, i]; vals[1] = cash; V = vals.sum()
        nav[i] = V; wbtc[i] = vals[0] / V if V > 0 else 0.0
        # decide after the close (on projected weights incl. pending orders)
        sc = SC[:, i]
        proj = vals / V if V > 0 else np.zeros(len(A))
        for o in pending:
            if o.get("amount") is not None:
                mv = min(o["amount"], cash) / V if V > 0 else 0.0; proj[1] -= mv
            else:
                mv = proj[o["src"]] * o["frac"]; proj[o["src"]] -= mv
            for d in o["dst"]:
                proj[d] += mv / len(o["dst"])
        held = proj > 1e-12
        cstar = np.max(sc)
        if sc[0] == cstar:
            pick = [0]
        elif sc[1] == cstar:
            pick = [1]
        else:
            pick = [int(a) for a in np.where(sc[2:] == cstar)[0] + 2]
        for a in np.where(held)[0]:
            if a in pick:
                continue
            c_i = sc[a] if np.isfinite(sc[a]) else (0.0 if a > 1 else sc[a])
            gap = cstar - c_i
            if gap >= p["H"] - 1e-12:
                f = min(1.0, gap)
                dst = pick
                if destinations is not None:
                    dst = destinations(i, a, pick, rng, vol_bins)
                moved = proj[a] * f; proj[a] -= moved
                for d in dst:
                    proj[d] += moved / len(dst)
                moves.append(dict(i=i, src=A[a], dst=[A[d] for d in dst], frac=f))
                pending.append(dict(due=i + lag, src=a, dst=list(dst), frac=f, tries=0))
    units_btc = nav * btc_close[0] / pd.Series(btc_close).ffill().to_numpy()
    return dict(nav=nav, units=units_btc, E=wbtc, moves=moves, fills=fills)


# ---------------------------------------------------------------- placebos (G6)
def placebo_random_dates(tgt, rng):
    """Same number and sizes of target changes, placed at random dates (sorted) in the segment."""
    ch = np.where(np.diff(np.r_[1.0, tgt]) != 0)[0]
    levels = tgt[ch]
    out = np.ones(len(tgt))
    if len(ch) == 0:
        return out
    pos = np.sort(rng.choice(np.arange(1, len(tgt)), size=len(ch), replace=False))
    for k, d in enumerate(pos):
        out[d:] = levels[k]
    return out


def placebo_block_shuffle(tgt, rng, block=90):
    blocks = [tgt[i:i + block] for i in range(0, len(tgt), block)]
    order = rng.permutation(len(blocks))
    return np.concatenate([blocks[k] for k in order])
