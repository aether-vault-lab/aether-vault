"""Aether Vault v6 cycle layer (BTC <-> cash only; the alt layer stays off).

Same execution rules as the v5 cycle layer (tiers, tranches, floor, cooldown, safety re-entry), so v5's
`CycleAltStrategy.targets` is reused unchanged. What changes is how the Top and Bottom scores are built:
  * Top score = weighted mean of the 8 v5 top signals PLUS 5 v6 families (cycle_v6.py): fraction of the
    previous confirmed cycle peak (pp), decaying threshold (dk), 4-year rolling percentile (pct),
    bearish divergence at all-time highs (div), and a realized-cap-growth LTH-spending proxy (lth).
    The family thresholds (pp_hot, dk_hot, pct_hot) are searched like every other setting.
  * Bottom score = the v5 bottom blend, but it only counts when at least `bot_min_agree` of the
    weighted bottom signals are individually hot (ramp >= 0.5): confluence to cut false alarms.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from cycle_v6 import v6_features, family_ramps, NEW_TOP_KEYS, FAMILIES
from strategy_v5 import compute_v5, CycleAltStrategy, V5_DEFAULT, TOP_KEYS, BOT_KEYS

V6_TOP_KEYS = TOP_KEYS + NEW_TOP_KEYS


def compute_v6(P):
    V = compute_v5(P)
    f, peaks = v6_features(P["cm"], P["index"], asof=P.get("asof"))
    V["v6f"] = f
    V["peaks"] = peaks
    return V


# Unfitted v6 reference rule: v5 textbook rule + all v6 families at round-number thresholds.
V6_DEFAULT = dict(V5_DEFAULT, **{f"wt_{k}": 1.0 for k in NEW_TOP_KEYS}, pp_hot=0.7, dk_hot=1.0, pct_hot=0.98,
                  bot_min_agree=2, alt_max=0.0)


class CycleV6Strategy(CycleAltStrategy):
    def __init__(self, V, assets, schedule, dates):
        schedule = [(s, dict(p, alt_max=0.0)) for s, p in schedule]
        super().__init__(V, assets, schedule, dates)
        T5 = V["top"][TOP_KEYS].to_numpy(float)
        Bm = self.botm
        self.sets, self.mats = [], []
        for start, p in schedule:
            fam = family_ramps(V["v6f"], p["pp_hot"], p["dk_hot"], p["pct_hot"])[NEW_TOP_KEYS].to_numpy(float)
            Tm = np.hstack([T5, fam])
            wt = np.array([p.get(f"wt_{k}", 0.0) for k in V6_TOP_KEYS])
            wb = np.array([p[f"wb_{k}"] for k in BOT_KEYS])
            T = self._wmean(Tm, wt)
            B = self._wmean(Bm, wb)
            hot_b = ((np.nan_to_num(Bm, nan=0.0) >= 0.5) & (wb > 0)).sum(axis=1)
            B = np.where(hot_b >= int(p["bot_min_agree"]), B, 0.0)
            if p["smooth"] > 1:
                T = pd.Series(T).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
                B = pd.Series(B).ewm(span=p["smooth"], adjust=False).mean().to_numpy()
            self.sets.append((dates.searchsorted(pd.Timestamp(start)), p, T, B))
            self.mats.append(Tm)
        self.famraw = V["v6f"]

    def explain(self, i, p, t, b):
        k = max(j for j, s in enumerate(self.sets) if s[0] <= i) if any(s[0] <= i for s in self.sets) else 0
        Tm = self.mats[k]
        hot_t = []
        for j, key in enumerate(V6_TOP_KEYS):
            if p.get(f"wt_{key}", 0) > 0 and np.isfinite(Tm[i, j]) and Tm[i, j] >= 0.5:
                if key in FAMILIES:
                    mem = ", ".join(f"{m}={self.famraw[m].iloc[i]:.2f}" for m in FAMILIES[key] if np.isfinite(self.famraw[m].iloc[i]))
                    hot_t.append(f"{key}={Tm[i, j]:.2f} ({mem})")
                else:
                    hot_t.append(f"{key}={self.sigraw[key][i]:.2f}")
        hot_b = [f"{key}={self.sigraw[key][i]:.2f}" for j, key in enumerate(BOT_KEYS)
                 if p[f"wb_{key}"] > 0 and np.isfinite(self.botm[i, j]) and self.botm[i, j] >= 0.5]
        return (f"TopScore {t:.2f}, BottomScore {b:.2f}; top signals hot: {'; '.join(hot_t) or 'none'}; "
                f"bottom signals hot: {', '.join(hot_b) or 'none'}")
