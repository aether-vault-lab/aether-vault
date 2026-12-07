"""Aether Vault v5 strategies.

Layer 1 - BTC cycle layer: mostly hold BTC. A Top score T and a Bottom score B (each 0..1, weighted mean
          of graded point-in-time cycle signals) drive tranche exits near tops and tranche re-entries
          near bottoms. A safety re-entry buys back if price runs well above our average exit price while
          in an uptrend (protects against selling a false top and never getting back in).
Layer 2 - Alt opportunity layer: point-in-time universe (a coin is eligible only after it has traded
          `min_age` days with enough dollar volume). Enter emerging leaders (relative strength vs BTC,
          momentum, breakouts); exit on blow-off extension, trailing stop, fading strength, or a BTC top
          signal; rotate into a clearly stronger leader when slots are full. Freed money goes to BTC
          (or cash while the cycle layer is de-risked).
Most days: no order. Every order carries a plain-English reason with the signals that fired.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from cycle import cycle_signals, ramps, TOP_RAMPS, BOTTOM_RAMPS
from strategy import Strategy

TOP_KEYS = list(TOP_RAMPS)
BOT_KEYS = list(BOTTOM_RAMPS)


def alt_features(P):
    close, vol, traded = P["close"], P["volume"], P["traded"]
    btc = close["BTC"]
    ratio = close.div(btc, axis=0)
    rs30 = np.log(ratio / ratio.shift(30))
    rs90 = np.log(ratio / ratio.shift(90))
    score = np.where(rs90.notna(), 0.5 * np.tanh(rs30 / 0.3) + 0.5 * np.tanh(rs90 / 0.6), np.tanh(rs30 / 0.3))
    score = pd.DataFrame(score, index=close.index, columns=close.columns).where(rs30.notna())
    hi90 = close.rolling(90, min_periods=20).max()
    score = score + 0.2 * (close >= 0.97 * hi90)
    sma50 = close.rolling(50, min_periods=20).mean()
    sma100 = close.rolling(100, min_periods=50).mean()
    age = traded.cumsum()
    dvol = (close * vol).rolling(30, min_periods=20).mean()
    return {"score": score, "above50": close > sma50, "ext": close / sma100, "age": age, "dvol": dvol}


def compute_v5(P):
    sig = cycle_signals(P["cm"], P["ext"], P["index"], asof=P.get("asof"))
    return {"sig": sig, "top": ramps(sig, TOP_RAMPS), "bot": ramps(sig, BOTTOM_RAMPS), "alt": alt_features(P),
            "sma200": P["close"]["BTC"].rolling(200, min_periods=200).mean()}


V5_DEFAULT = dict(
    **{f"wt_{k}": 1.0 for k in TOP_KEYS}, **{f"wb_{k}": 1.0 for k in BOT_KEYS},
    smooth=1, top_th=0.5, top_step=0.1, tranche=0.25, floor=0.0, bot_th=0.5, cooldown=14, reentry_up=0.5,
    alt_max=0.0, slots=2, min_age=60, min_dvol=1e6, enter_rs=0.3, blowoff=3.0, trail=0.35,
    rotate_margin=0.3, alt_off_top=0.4, exit_rs=-0.2, min_hold=14,
)


class CycleAltStrategy(Strategy):
    def __init__(self, V, assets, schedule, dates):
        self.assets = assets
        self.N = len(assets)
        self.b = assets.index("BTC")
        A = V["alt"]
        self.score = A["score"][assets].to_numpy(float)
        self.above50 = A["above50"][assets].to_numpy(bool)
        self.ext = A["ext"][assets].to_numpy(float)
        self.age = A["age"][assets].to_numpy(float)
        self.dvol = A["dvol"][assets].to_numpy(float)
        self.sma200 = V["sma200"].to_numpy(float)
        self.altmask = np.array([a != "BTC" for a in assets])
        Tm = V["top"][TOP_KEYS].to_numpy(float)
        Bm = V["bot"][BOT_KEYS].to_numpy(float)
        self.topm, self.botm = Tm, Bm
        self.sigraw = {k: V["sig"][k].to_numpy(float) for k in set(TOP_KEYS) | set(BOT_KEYS)}
        self.sets = []
        for start, p in schedule:
            wt = np.array([p[f"wt_{k}"] for k in TOP_KEYS]); wb = np.array([p[f"wb_{k}"] for k in BOT_KEYS])
            T = self._wmean(Tm, wt); B = self._wmean(Bm, wb)
            if p["smooth"] > 1:
                T = pd.Series(T).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
                B = pd.Series(B).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
            self.sets.append((dates.searchsorted(pd.Timestamp(start)), p, T, B))

    @staticmethod
    def _wmean(M, w):
        """weighted mean over AVAILABLE signals only (missing data neither helps nor hurts)."""
        if w.sum() <= 0:
            return np.zeros(len(M))
        avail = np.isfinite(M)
        num = np.where(avail, M, 0) @ w
        den = avail.astype(float) @ w
        return np.where(den > 0, num / np.maximum(den, 1e-12), 0.0)

    def _active(self, i):
        cur = self.sets[0]
        for s in self.sets:
            if s[0] <= i:
                cur = s
        return cur

    def scores(self, i):
        _, p, T, B = self._active(i)
        return T[i], B[i]

    def explain(self, i, p, t, b):
        T, B = self.topm[i], self.botm[i]
        hot_t = [f"{k}={self.sigraw[k][i]:.2f}" for j, k in enumerate(TOP_KEYS)
                 if p[f"wt_{k}"] > 0 and np.isfinite(T[j]) and T[j] >= 0.5]
        hot_b = [f"{k}={self.sigraw[k][i]:.2f}" for j, k in enumerate(BOT_KEYS)
                 if p[f"wb_{k}"] > 0 and np.isfinite(B[j]) and B[j] >= 0.5]
        return (f"TopScore {t:.2f}, BottomScore {b:.2f}; top signals hot: {', '.join(hot_t) or 'none'}; "
                f"bottom signals hot: {', '.join(hot_b) or 'none'}")

    def reset(self, eng):
        self.level = 1.0          # target crypto exposure set by the cycle layer
        self.exit_px = []         # BTC prices of tranche exits (for safety re-entry)
        self.last_cycle_day = -10**9
        self.peak, self.entry_day, self.exit_day = {}, {}, {}
        self.last_rotation = -10**9
        self.started = False
        self.reasons = {}

    def targets(self, i, eng):
        _, p, T, B = self._active(i)
        px = eng.close_v[i]
        V = eng.value(px)
        if V <= 0 or not np.isfinite(eng.close[i, self.b]):
            return None
        day = eng.day_num[i]
        t, bsc = T[i], B[i]
        self.reasons = {}
        changed = not self.started
        if not self.started:
            self.reasons["BTC"] = "initial BTC core"
        self.started = True
        # ---------- layer 1: cycle ----------
        if day - self.last_cycle_day >= p["cooldown"]:
            tiers = [p["top_th"] + k * p["top_step"] for k in range(3)]
            want = self.level
            n_hot = sum(t >= x for x in tiers)
            if n_hot:
                want = min(want, max(p["floor"], 1.0 - n_hot * p["tranche"]))
            if bsc >= p["bot_th"] and self.level < 1.0:
                want = min(1.0, self.level + p["tranche"] * (2 if bsc >= p["bot_th"] + p["top_step"] else 1))
            safety = False
            if (self.level < 1.0 and p["reentry_up"] is not None and self.exit_px and t < p["top_th"]
                    and px[self.b] > np.mean(self.exit_px) * (1 + p["reentry_up"]) and px[self.b] > self.sma200[i]):
                want, safety = 1.0, True
            if abs(want - self.level) > 1e-9:
                why = self.explain(i, p, t, bsc)
                if want < self.level:
                    self.reasons["BTC"] = f"CYCLE TOP tranche: exposure {self.level:.0%}->{want:.0%} | {why}"
                    self.exit_px.append(px[self.b])
                elif safety and bsc < p["bot_th"]:
                    self.reasons["BTC"] = (f"SAFETY RE-ENTRY: BTC > {1 + p['reentry_up']:.0%} of avg exit price and above "
                                           f"200d MA | exposure {self.level:.0%}->100%")
                else:
                    self.reasons["BTC"] = f"CYCLE BOTTOM tranche: exposure {self.level:.0%}->{want:.0%} | {why}"
                if want >= 1.0:
                    self.exit_px = []
                self.level = want
                self.last_cycle_day = day
                changed = True
        # ---------- layer 2: alts ----------
        cur = np.where(eng.qty > 0, eng.qty * px, 0.0) / V
        held = list(np.nonzero((eng.qty > 0) & self.altmask)[0])
        tw, exits = {}, set()
        for k in held:
            self.peak[k] = max(self.peak.get(k, px[k]), px[k])
            sc = self.score[i, k]
            hard = self.ext[i, k] > p["blowoff"] or t >= p["alt_off_top"] or p["alt_max"] <= 0
            soft = (not np.isfinite(sc) or sc < p["exit_rs"] or px[k] < self.peak[k] * (1 - p["trail"]))
            if hard or (soft and day - self.entry_day.get(k, -10**9) >= p["min_hold"]):
                exits.add(k)
                if self.ext[i, k] > p["blowoff"]:
                    r = "blow-off: price %.1fx its 100d avg" % self.ext[i, k]
                elif t >= p["alt_off_top"]:
                    r = "BTC TopScore %.2f >= %.2f (risk-off for alts)" % (t, p["alt_off_top"])
                elif p["alt_max"] <= 0:
                    r = "alt sleeve disabled in this year's model"
                elif px[k] < self.peak[k] * (1 - p["trail"]):
                    r = "trailing stop: %.0f%% below peak since entry" % (100 * (1 - px[k] / self.peak[k]))
                else:
                    r = "relative strength vs BTC faded (score %.2f)" % sc if np.isfinite(sc) else "no data"
                self.reasons[self.assets[k]] = "ALT EXIT: " + r
        keep = [k for k in held if k not in exits]
        slots = int(p["slots"])
        if p["alt_max"] > 0 and t < p["alt_off_top"] and self.level >= 1.0:
            ok = (self.altmask & (self.age[i] >= p["min_age"]) & (self.dvol[i] >= p["min_dvol"]) & self.above50[i]
                  & np.isfinite(self.score[i]) & (self.score[i] > p["enter_rs"]) & (self.ext[i] < p["blowoff"])
                  & np.isfinite(eng.close[i]))
            ok[keep] = False
            for k, d0 in self.exit_day.items():
                if day - d0 < 30:
                    ok[k] = False
            cand = np.nonzero(ok)[0]
            cand = list(cand[np.argsort(-self.score[i, cand])])
            new = []
            while len(keep) + len(new) < slots and cand:
                new.append(cand.pop(0))
            if cand and len(keep) == slots and day - self.last_rotation >= 30:   # rotation (max 1 per 30 days)
                weakest = min(keep, key=lambda k: self.score[i, k])
                if (self.score[i, cand[0]] - self.score[i, weakest] > p["rotate_margin"]
                        and day - self.entry_day.get(weakest, -10**9) >= p["min_hold"]):
                    self.last_rotation = day
                    exits.add(weakest); keep.remove(weakest); new.append(cand[0])
                    self.reasons[self.assets[weakest]] = (f"ROTATE OUT -> {self.assets[cand[0]]}: RS score "
                                                          f"{self.score[i, weakest]:.2f} vs {self.score[i, cand[0]]:.2f}")
                    self.reasons[self.assets[cand[0]]] = f"ROTATE IN (replacing {self.assets[weakest]})"
            for k in new:
                tw[k] = p["alt_max"] / slots
                self.peak[k] = px[k]
                self.entry_day[k] = day
                self.reasons.setdefault(self.assets[k], "ALT ENTRY: emerging leader, RS score %.2f, %.2fx 100d avg, listed %dd"
                                        % (self.score[i, k], self.ext[i, k], self.age[i, k]))
        if exits or tw:
            changed = True
        for k in exits:
            self.peak.pop(k, None)
            self.exit_day[k] = day
        alt_w = sum(cur[k] for k in keep)
        if not changed:
            btc_t = max(self.level - alt_w, 0.0)
            if abs(btc_t - cur[self.b]) <= 0.10:   # BTC drift check only; alt winners may run
                return None
        out, alt_total = {}, 0.0
        for k in keep:
            out[self.assets[k]] = cur[k]; alt_total += cur[k]
        for k, w in tw.items():
            out[self.assets[k]] = w; alt_total += w
        if alt_total > self.level:   # de-risk: scale alts down to fit
            for a in out:
                out[a] *= self.level / alt_total
            alt_total = self.level
        out["BTC"] = max(self.level - alt_total, 0.0)
        if "BTC" not in self.reasons:
            self.reasons["BTC"] = "fund/absorb alt trades" if (exits or tw) else "drift rebalance (>10%)"
        return {a: w for a, w in out.items() if w > 1e-9}


class Oracle(Strategy):
    """UNATTAINABLE perfect-hindsight reference: all-in BTC at each hindsight bottom, all-out at each top.
    Orders are placed the day BEFORE so they fill at the open of the actual top/bottom day."""
    def __init__(self, dates, events):
        self.act = {}
        self.events = events
        for d, _, kind, *_ in events:
            j = dates.searchsorted(d) - 1
            if 0 <= j < len(dates):
                self.act[j] = "sell" if kind.startswith("top") else "buy"
        self.reasons = {}

    def reset(self, eng):
        self.first = True

    def targets(self, i, eng):
        if self.first:
            self.first = False
            prior = [e for e in self.events if e[0] <= eng.dates[i]]
            if prior and prior[-1][2].startswith("top"):
                return None   # hindsight says we are in a bear market: wait in cash for the bottom
            self.reasons = {"BTC": "initial"}
            return {"BTC": 1.0}
        a = self.act.get(i)
        if a == "sell":
            self.reasons = {"BTC": "HINDSIGHT top"}
            return {}
        if a == "buy":
            self.reasons = {"BTC": "HINDSIGHT bottom"}
            return {"BTC": 1.0}
        return None
