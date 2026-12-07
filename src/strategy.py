"""Strategies. A strategy sees the engine's CURRENT state and features up to day i only.

WeightedStrategy = the Aether Vault v4 prototype:
  regime score S = weighted mean of market features (BTC trend/momentum/valuation/sentiment/derivs/macro)
  total crypto exposure = clip(base + slope*S, expo_min, 1)
  alt sleeve: top-k Coinbase alts by alt score (trend, momentum, strength vs BTC) when S is supportive
  tranche sizing: only act when an asset is more than `band` off target, then move `step` of the gap
  tax-aware: when trimming and the signal is not urgent, only sell lots that are long-term or at a loss
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from features import MARKET_FEATURES, ALT_FEATURES

DEFAULT = dict(
    w_trend200=1.0, w_mom90=0.5, w_mom30=0.0, w_stretch=0.5, w_mvrv=0.5, w_fng=0.3, w_funding=0.3, w_rates=0.0,
    w_ex_netflow=0.3, w_ex_reserve=0.3, w_vol_surge=0.3, w_taker_buy=0.3,
    smooth=7, expo_base=0.7, expo_slope=0.8, expo_min=0.3,
    alt_max=0.2, alt_top_k=2, alt_thresh=0.2, alt_regime_min=0.0, wa_trend200=1.0, wa_mom90=0.5, wa_rs_btc=1.0,
    band=0.10, step=0.5, tax_defer=True, defer_urgency=0.5,
    min_agree=2, cooldown=7, rotate_margin=0.3,
)


class Strategy:
    def reset(self, eng):
        pass

    def targets(self, i, eng):
        raise NotImplementedError


class BuyHold(Strategy):
    def __init__(self, weights):
        self.w = weights

    def reset(self, eng):
        self.done = False

    def targets(self, i, eng):
        if self.done:
            return None
        self.done = True
        return dict(self.w)


class SMATrend(Strategy):
    """100% BTC when BTC close > 200d SMA, else cash."""
    def __init__(self, feats):
        self.sig = (feats["mkt"]["trend200"].to_numpy() > 0)
        self.valid = np.isfinite(feats["mkt"]["trend200"].to_numpy())

    def reset(self, eng):
        self.state = None

    def targets(self, i, eng):
        if not self.valid[i]:
            return None
        s = bool(self.sig[i])
        if s == self.state:
            return None
        self.state = s
        return {"BTC": 1.0} if s else {}


class WeightedStrategy(Strategy):
    """Confluence-gated, tranche-sized BTC core + rotating alt sleeve.

    Most days produce NO order. An order is only issued when:
      * the ideal weight of an asset is more than `band` away from its current weight, AND
      * at least `min_agree` of the active (non-zero-weight) indicators point the same way
        (strongly: |feature| > 0.25), AND
      * at least `cooldown` days have passed since the last trade,
      except URGENT de-risking (regime score below -defer_urgency), which skips the cooldown.
    Alt sleeve rotation: a held alt is kept while its score stays above (alt_thresh - 0.2);
    when slots are full, the weakest holding is swapped for the best non-held candidate only if
    the candidate's score beats it by `rotate_margin`.
    """

    def __init__(self, feats, assets, schedule, dates):
        self.assets = assets
        self.btc = assets.index("BTC")
        self.alt_idx = [k for k, a in enumerate(assets) if a != "BTC"]
        mkt = feats["mkt"]
        X = mkt[MARKET_FEATURES].fillna(0.0).to_numpy(float)
        self.alt = {f: feats["alt"][f][assets].to_numpy(float) for f in ALT_FEATURES}
        self.sets = []
        for start, p in schedule:
            ws = np.array([p.get(f"w_{f}", 0.0) for f in MARKET_FEATURES])
            if ws.sum() <= 0:
                S = np.zeros(len(mkt)); up = dn = np.zeros(len(mkt))
            else:
                S = pd.Series(X @ ws / ws.sum(), index=mkt.index)
                if p["smooth"] > 1:
                    S = S.ewm(span=p["smooth"], adjust=False).mean()
                S = S.to_numpy()
                act = ws > 0
                up = (X[:, act] > 0.25).sum(1)
                dn = (X[:, act] < -0.25).sum(1)
            wa = np.array([p.get(f"wa_{f}", 0.0) for f in ALT_FEATURES])
            A = sum(self.alt[f] * w for f, w in zip(ALT_FEATURES, wa)) / max(wa.sum(), 1e-9)
            self.sets.append((dates.searchsorted(pd.Timestamp(start)), p, S, A, up, dn))
        self.trend_valid = np.isfinite(mkt["trend200"].to_numpy())

    def _active(self, i):
        cur = self.sets[0]
        for s in self.sets:
            if s[0] <= i:
                cur = s
        return cur

    def ideal(self, i, held):
        _, p, S, A, up, dn = self._active(i)
        s = S[i]
        expo = float(np.clip(p["expo_base"] + p["expo_slope"] * s, p["expo_min"], 1.0))
        tgt, picks = {}, []
        k_slots = int(p["alt_top_k"])
        if p["alt_max"] > 0 and s > p["alt_regime_min"]:
            sc = A[i]
            keep = [k for k in held if np.isfinite(sc[k]) and sc[k] > p["alt_thresh"] - 0.2]
            cands = sorted([k for k in self.alt_idx if k not in keep and np.isfinite(sc[k]) and sc[k] > p["alt_thresh"]],
                           key=lambda k: -sc[k])
            picks = sorted(keep, key=lambda k: -sc[k])[:k_slots]
            while len(picks) < k_slots and cands:
                picks.append(cands.pop(0))
            if cands and picks:  # rotation: swap weakest holding for a clearly better candidate
                weakest = min(picks, key=lambda k: sc[k])
                if sc[cands[0]] - sc[weakest] > p["rotate_margin"]:
                    picks[picks.index(weakest)] = cands[0]
        alts_total = 0.0
        if picks:
            per = min(p["alt_max"], expo) / k_slots   # unfilled slots stay in BTC
            for k in picks:
                tgt[self.assets[k]] = per
                alts_total += per
        tgt["BTC"] = expo - alts_total
        return tgt, s, p, up[i], dn[i]

    def targets(self, i, eng):
        if not self.trend_valid[i]:
            return None
        px = eng.close[i]
        V = eng.value(np.nan_to_num(px))
        if V <= 0:
            return None
        held = [k for k in self.alt_idx if eng.qty[k] > 0]
        ideal, s, p, up, dn = self.ideal(i, held)
        day = eng.day_num[i]
        urgent = s < -p["defer_urgency"]
        if day - eng.last_trade_day < p["cooldown"] and not urgent:
            return None
        cur = {a: (eng.qty[k] * px[k] / V if eng.qty[k] > 0 else 0.0) for k, a in enumerate(self.assets)}
        out, changed = {}, False
        for k, a in enumerate(self.assets):
            t, c = ideal.get(a, 0.0), cur[a]
            gap = t - c
            rotating_out = (a != "BTC" and t == 0.0 and c > 0)
            new = c
            if rotating_out:
                new = 0.0
            elif abs(gap) > p["band"]:
                agree = up if gap > 0 else dn
                if agree >= p["min_agree"] or (gap < 0 and urgent):
                    new = c + p["step"] * gap
                    if abs(t - new) < 0.02:
                        new = t
            if new < c and p["tax_defer"] and not urgent:
                ok_val = sum(q * px[k] for q, uc, d in eng.lots[k] if day - d > 365 or px[k] <= uc)
                new = max(new, c - ok_val / V)
            if abs(new - c) > 1e-9:
                changed = True
            out[a] = new
        if not changed:
            return None
        return {a: w for a, w in out.items() if w > 1e-9}
