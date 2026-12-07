"""Secondary arm (alt sleeve; 'survivorship-biased, report-only; not used for the statistical claim'). Membership is
members_eligible_200 from the pinned as-of daily file minus BTC, ETH and SOL. B and c4 come from the frozen score_frame
copy on each alt's pinned daily candles (RS vs BTC from BTC's frame)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as K
from . import pure_blocks as PB

HOLD = ["__HOLD__"]          # more than K qualify with no separation >= 0.01: nothing moves (INTERP-10)


class Secondary:
    def __init__(self, cal, candles: dict, members: dict, dv30: dict, intervals: pd.DataFrame | None = None):
        self.cal = cal
        # delisted coins: index of the last real candle per the pinned as-of intervals (delist_last_real_candle_date);
        # listed-life gaps of coins that come back are never haircut (plan test i)
        self.delist_idx = {}
        if intervals is not None and "delist_last_real_candle_date" in intervals.columns:
            from .inputs import interval_dates       # Delta 5: blank/NA = not delisted; UNKNOWN or non-ISO = PinError (was errors='coerce')
            for tk, (_lo, ts) in interval_dates(intervals).items():
                if ts is not None:
                    j = cal.get_indexer([ts])[0]
                    if j >= 0:
                        self.delist_idx[tk] = j
        Fb = PB.score_frame(candles["BTC"], None)
        self.Bbtc = Fb["B"].reindex(cal).to_numpy(float)
        self.alts = sorted(a for a in candles if a not in ("BTC", "ETH", "SOL"))
        self.B, self.c4 = {}, {}
        for a in self.alts:
            F = PB.score_frame(candles[a], Fb)
            if len(F) == 0:
                self.B[a] = np.full(len(cal), np.nan); self.c4[a] = np.zeros(len(cal), bool)
                continue
            self.B[a] = F["B"].reindex(cal).to_numpy(float)
            self.c4[a] = np.nan_to_num(F["c4"].astype(float).reindex(cal).to_numpy(float), nan=0.0) > 0
        mem = np.zeros((len(cal), len(self.alts)), bool)
        pos = {a: j for j, a in enumerate(self.alts)}
        for d, s in members.items():
            ii = cal.get_indexer([pd.Timestamp(d)])[0]
            if ii >= 0:
                for a in s:
                    if a in pos:
                        mem[ii, pos[a]] = True
        self.mem, self.pos, self.dv30 = mem, pos, dv30
        self.fail = {a: 0 for a in self.alts}

    def entry_ok(self, a, i, m):
        Ba = self.B[a][i]
        return bool(self.mem[i, self.pos[a]] and np.isfinite(Ba) and np.isfinite(self.Bbtc[i])
                    and Ba >= self.Bbtc[i] + m and self.c4[a][i] and Ba >= K.B2_MIN_B)

    def b2_pick(self, i, b2):
        m, Kmax = b2
        q = sorted(((self.B[a][i], a) for a in self.alts if self.entry_ok(a, i, m)), reverse=True)
        if not q:
            return None
        if len(q) <= Kmax:
            return [a for _b, a in q]
        if q[Kmax - 1][0] - q[Kmax][0] >= K.B2_SEP:
            return [a for _b, a in q[:Kmax]]
        return HOLD

    def size_mult(self, a, i):
        dv = self.dv30.get(a)
        return 0.5 if (dv is not None and np.isfinite(dv[i]) and dv[i] < 1e6) else 1.0

    def rotations(self, bk, i, busy, gap_ok, m=0.10):
        out = set()
        for a in self.alts:
            if bk.units.get(a, 0) <= 0:
                self.fail[a] = 0
                continue
            self.fail[a] = 0 if self.entry_ok(a, i, m) else self.fail[a] + 1
            if self.fail[a] >= K.ROTATE_CLOSES and a not in busy and gap_ok(bk, a, i):
                out.add(a)
        return out

    def haircut(self, a, i) -> bool:
        """Plan L63 / test (i): True from the close of the 3rd missing bar after the last real candle (i - j >= 3) of a
        coin whose delist_last_real_candle_date is set. At that close the engine closes the position to cash at the last
        real close x 0.5 (tagged fill); no units remain."""
        return delist_due(self.delist_idx, a, i)

    def last_real_index(self, a):
        return self.delist_idx.get(a)


def delist_due(delist_idx: dict | None, a, i) -> bool:
    j = (delist_idx or {}).get(a)
    return j is not None and i - j >= K.DELIST_MISSING_BARS


def delist_close(units: float, last_real_close: float, cost: float = K.COST) -> float:
    """Cash from closing a delisted position: units x last real close x (1 - 0.50) x (1 - cost) [INTERP-12: the ordinary
    0.5% per-side cost applies to the close-out like any sell fill; lambda is not a cash cost in this model (it enters J
    per event, and the tagged close-out fill counts as one event like any other fill)]."""
    if not (units > 0) or not np.isfinite(last_real_close):
        return 0.0
    return float(units * last_real_close * (1 - K.DELIST_HAIRCUT) * (1 - cost))
