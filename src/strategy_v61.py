"""Aether Vault v6.1 cycle layer: symmetric, staged sells AND buys (BTC <-> cash only).

Each config is a small state machine that turns point-in-time signals into a target BTC exposure
level L (1 = fully in BTC, 0 = all cash). Decisions use data up to day i's close; the engine fills at
day i+1's open. Four legs:
  SELL 1  pre-peak   : while the TOP rule is on, sell `s_pre` per step (cooldown `cd_sell`), down to 1-max_pre.
  SELL 2  post-peak  : top-catcher. A run is ending when BTC is dd_k..dd_arm below its 365-day high, closes
                       below its n-day average, and the run was big (365d high / 365d low >= R). Sell `s_post`
                       per step down to `floor`. Armed only after a NEW 365-day high and disarmed once the
                       drawdown reaches dd_arm (so it never sells the same bear market twice).
  BUY 1   capitulation: while the BOTTOM rule is on, buy `s_cap` per step (cooldown `cd_buy`), up to cap_max.
  BUY 2   post-bottom : once the drawdown from the 365d high has reached dd_arm since we went below 100%,
                       buy `s_rec` per step while BTC is >= u above its 180-day low and above its m-day average.
  SAFETY  (optional)  : back to 100% if BTC trades `reentry_up` above our average exit price and above its 200d MA.
No price or valuation level is scaled down cycle over cycle (no diminishing-returns assumption).
"""
from __future__ import annotations
import numpy as np
from strategy import Strategy


def rule_array(spec, prims, n, family=None):
    """Rule kinds (all causal):
      "count"    : on when >= need of the listed primitives are on (need=len -> AND; 2 of 3 -> vote)
      "famvote"  : on when >= need distinct signal FAMILIES have at least one listed primitive on
      "weighted" : on when sum(w * on) / sum(w) >= th
    Optional confirmation gate: same day (seq=0) -> rule AND gate; sequential (seq=N) -> the rule fired on
    any of the last N days (incl. today) AND the gate (trend break / reclaim) is on today."""
    if not spec or not spec.get("prims"):
        return np.zeros(n, bool)
    kind = spec.get("kind", "count")
    if kind == "weighted":
        w = np.array(spec["w"], float)
        num = sum(wk * prims[p] for wk, p in zip(w, spec["prims"]))
        out = num / w.sum() >= spec["th"] - 1e-12
    elif kind == "famvote":
        fams = {}
        for p in spec["prims"]:
            f = family[p]
            fams[f] = fams[f] | prims[p] if f in fams else prims[p].copy()
        out = sum(v.astype(int) for v in fams.values()) >= spec["need"]
    else:
        cnt = np.zeros(n, int)
        for p in spec["prims"]:
            cnt += prims[p]
        out = cnt >= spec["need"]
    if spec.get("gate"):
        seq = int(spec.get("seq", 0) or 0)
        if seq > 0:
            c = np.concatenate([[0], np.cumsum(out.astype(int))])
            lo = np.maximum(np.arange(n) + 1 - seq, 0)
            out = (c[np.arange(n) + 1] - c[lo]) > 0
        out = out & prims[spec["gate"]]
    return out


def rule_name(spec):
    if not spec or not spec.get("prims"):
        return "none"
    ps, kind = spec["prims"], spec.get("kind", "count")
    if kind == "weighted":
        core = "weighted[" + ", ".join(f"{w:.2f}*{p}" for w, p in zip(spec["w"], ps)) + f"]>={spec['th']:.2f}"
    elif kind == "famvote":
        core = f"{spec['need']}-of-families({', '.join(ps)})"
    else:
        core = ps[0] if len(ps) == 1 else (" AND ".join(ps) if spec["need"] == len(ps) else f"{spec['need']}-of-{len(ps)}({', '.join(ps)})")
    if spec.get("gate"):
        core += (f" then {spec['gate']} within {spec['seq']}d" if spec.get("seq") else f" AND {spec['gate']}")
    return core


def rule_class(spec):
    if not spec or not spec.get("prims"):
        return "none"
    if spec.get("gate"):
        return "sequential_confirm" if spec.get("seq") else "same_day_gate"
    k = spec.get("kind", "count")
    return {"famvote": "family_vote", "weighted": "weighted_confluence"}.get(k, "single" if len(spec["prims"]) == 1 else "and_or_vote")


def level_path(cfg, TOP, BOT, M, px, family=None):
    """Return (levels[n], events{i: reason}). Pure function of arrays up to each i (point-in-time)."""
    n = len(px)
    top = rule_array(cfg["top"], TOP, n, family)
    bot = rule_array(cfg["bot"], BOT, n, family)
    slope = M["sma50_slope20"]
    post, rec = cfg.get("post"), cfg.get("rec")
    dd365, run365, up180 = M["dd365"], M["run365"], M["up180"]
    sma_post = M[f"px_sma{post['n']}"] if post else None
    sma_rec = M[f"px_sma{rec['m']}"] if rec else None
    sma200 = M["px_sma200"]
    L, last_s, last_b = 1.0, -10**9, -10**9
    exits, armed_bot, post_ok = [], False, False
    out = np.ones(n)
    ev = {}
    floor_pre = max(cfg["floor"], 1 - cfg["max_pre"])
    for i in range(n):
        p = px[i]
        if not np.isfinite(p):
            out[i] = L; continue
        d = dd365[i]
        if np.isfinite(d):
            if d <= 1e-12: post_ok = True
            if d >= cfg["dd_arm"]:
                post_ok = False
                if L < 1: armed_bot = True
        newL, why = L, None
        if i - last_s >= cfg["cd_sell"] and i - last_b >= cfg["cd_buy"]:
            if top[i] and L > floor_pre + 1e-9:
                newL, why = max(floor_pre, L - cfg["s_pre"]), "PRE-PEAK sell: " + rule_name(cfg["top"])
            elif (post and post_ok and np.isfinite(d) and post["dd_k"] <= d < cfg["dd_arm"] and sma_post[i] < 1
                  and run365[i] >= post["R"] and L > cfg["floor"] + 1e-9 and (not post.get("slope") or slope[i] < 0)):
                newL, why = max(cfg["floor"], L - post["s_post"]), (f"POST-PEAK sell: {d:.0%} below 365d high, below {post['n']}d MA, "
                                                                     f"run {run365[i]:.1f}x")
        if why is None and L < 1 - 1e-9 and i - last_b >= cfg["cd_buy"] and i - last_s >= cfg["cd_buy"]:
            if bot[i] and L < cfg["cap_max"] - 1e-9:
                newL, why = min(cfg["cap_max"], L + cfg["s_cap"]), "CAPITULATION buy: " + rule_name(cfg["bot"])
            elif rec and armed_bot and up180[i] >= rec["u"] and sma_rec[i] >= 1:
                newL, why = min(1.0, L + rec["s_rec"]), f"POST-BOTTOM buy: {up180[i]:.0%} above 180d low, above {rec['m']}d MA"
            elif (cfg.get("reentry_up") is not None and exits and p > np.mean(exits) * (1 + cfg["reentry_up"])
                  and sma200[i] > 1):
                newL, why = 1.0, f"SAFETY re-entry: BTC > {1 + cfg['reentry_up']:.2f}x avg exit price, above 200d MA"
        if why is not None and abs(newL - L) > 1e-9:
            if newL < L:
                exits.append(p); last_s = i
            else:
                last_b = i
            ev[i] = f"{why} | exposure {L:.0%}->{newL:.0%}"
            if why.startswith("POST-PEAK"):
                ev[i] = "[HARD RISK EXIT] " + ev[i]
            L = newL
            if L >= 1 - 1e-9:
                L, exits, armed_bot = 1.0, [], False
        out[i] = L
    return out, ev


class LevelFollower(Strategy):
    """Follows a precomputed target-exposure path (one config, or the mean of an ensemble's paths) under the
    Tax & Risk ladder rules (`internal/av-tax-risk/v6_rotation_rules.md`), enforced on ACTUAL trades:
      * at most `max_per_year` ladder trades in any 365 days and at most 2 per direction in any 90 days
      * at least 14 days between ladder trades
      * no sell within 21 days after a buy and no buy within 21 days after a sell, unless the sell is a hard
        risk exit (post-peak drawdown/trend-break sell, tagged [HARD RISK EXIT])
      * portfolio turnover (USD traded in the last 365 days / account value) at most `max_turnover`
      * `ltdefer` N days: a SOFT sell is postponed while any lot it would sell is short-term, has a gain and
        turns long-term within N days (never applied to hard risk exits)
    A blocked trade is retried the next day. Taxes paid by the engine are not ladder trades."""
    def __init__(self, assets, target, events, band=0.05, ltdefer=0, constrained=True, max_per_year=4, max_turnover=1.0):
        self.b = assets.index("BTC")
        self.target, self.events, self.band = target, events, band
        self.ltdefer, self.constrained = (ltdefer if hasattr(ltdefer, "__len__") else int(ltdefer or 0)), constrained
        self.max_per_year, self.max_turnover = max_per_year, max_turnover

    def reset(self, eng):
        self.started, self.last_t, self.reasons = False, None, {}
        self.hist = []          # (day, side, usd)
        self.blocked = {}       # reason -> days blocked (diagnostic)

    def _defer(self, eng, i, q_sell):
        n_def = int(self.ltdefer[i]) if hasattr(self.ltdefer, "__len__") else self.ltdefer
        if n_def <= 0:
            return False
        day = eng.day_num[i]; px = eng.close_v[i, self.b]
        lots = eng.lots[self.b]
        rem = q_sell
        for j in eng.lot_order(self.b, px, day):
            if rem <= 1e-12: break
            q, uc, d = lots[j]
            if not eng.is_lt(d, day) and px > uc and eng.lt_first[d] - day <= n_def:
                return True
            rem -= q
        return False

    def _allowed(self, eng, i, side, usd, V, hard):
        day = eng.day_num[i]
        h = [x for x in self.hist if day - x[0] < 365]
        why = None
        if h and day - h[-1][0] < 14: why = "rung spacing <14d"
        elif side == "SELL" and not hard and any(s == "BUY" and day - d < 21 for d, s, _ in h): why = "sell <21d after buy"
        elif side == "BUY" and any(s == "SELL" and day - d < 21 for d, s, _ in h): why = "buy <21d after sell"
        elif len(h) >= self.max_per_year: why = f">{self.max_per_year} ladder trades/365d"
        elif sum(1 for d, s, _ in h if s == side and day - d < 90) >= 2: why = "2 per direction per 90d"
        elif (sum(u for _, _, u in h) + usd) / V > self.max_turnover: why = f"turnover >{self.max_turnover}x/yr"
        if why:
            self.blocked[why] = self.blocked.get(why, 0) + 1
        return why is None

    def targets(self, i, eng):
        px = eng.close_v[i]
        V = eng.value(px)
        if V <= 0 or not np.isfinite(eng.close[i, self.b]):
            return None
        t = float(self.target[i])
        self.reasons = {}
        if not self.started:
            self.started, self.last_t = True, t
            self.reasons["BTC"] = "initial BTC core" + (f" at {t:.0%} (model exposure)" if t < 1 else "")
            return {"BTC": t} if t > 0 else {}
        cur = eng.qty[self.b] * px[self.b] / V
        signal = abs(t - self.last_t) >= self.band or (t != self.last_t and t in (0.0, 1.0))
        drift = abs(cur - t) > 0.10
        if not (signal or drift) or abs(cur - t) < 1e-6:
            if signal: self.last_t = t
            return None
        why = self.events.get(i, f"target exposure {self.last_t:.0%}->{t:.0%}") if signal else "drift rebalance (>10%)"
        side = "SELL" if t < cur else "BUY"
        hard = "[HARD RISK EXIT]" in why or (signal and any("[HARD RISK EXIT]" in self.events.get(k, "") for k in range(max(0, i - 30), i + 1)))
        usd = abs(cur - t) * V
        if self.constrained and not self._allowed(eng, i, side, usd, V, hard):
            return None
        if side == "SELL" and not hard and self._defer(eng, i, (cur - t) * V / px[self.b]):
            self.blocked["ltdefer"] = self.blocked.get("ltdefer", 0) + 1
            return None
        self.reasons["BTC"] = why
        self.last_t = t
        self.hist.append((eng.day_num[i], side, usd))
        return {"BTC": t} if t > 0 else {}


def ensemble_path(paths):
    """paths: list of (levels, events). Mean level; event text lists the members that moved that day."""
    L = np.mean([p for p, _ in paths], axis=0)
    ev = {}
    for k, (_, e) in enumerate(paths):
        for i, r in e.items():
            ev.setdefault(i, []).append(f"m{k + 1}: {r}")
    return L, {i: f"ENSEMBLE ({len(paths)} members) -> " + " || ".join(v) for i, v in ev.items()}
