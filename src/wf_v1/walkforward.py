"""Walk-forward schedule, objective J, coordinate-wise in-sample selection and the stitched OOS replay (plan 3, 6)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as K
from .engine import Settings

H_OF = {"H0": 0, "H1": 1, "H2": 2}


def blocks(cal) -> list:
    """[(first index, last index)] of the calendar-quarter OOS blocks from OOS_START to the last calendar day."""
    out = []
    q = pd.Timestamp(K.OOS_START)
    while q <= cal[-1]:
        nq = q + pd.offsets.QuarterBegin(startingMonth=1)
        lo = cal.get_loc(q); hi = cal.get_loc(min(nq - pd.Timedelta(days=1), cal[-1]))
        out.append((lo, hi)); q = nq
    return out


def events(fills, lo, hi) -> int:
    """One executed order of one asset on one day = one event."""
    return len({(f["i"], f["asset"]) for f in fills if lo <= f["i"] <= hi})


def sells_by_year(fills, cal) -> dict:
    out = {}
    for f in fills:
        if f["side"] == "sell":
            y = cal[f["i"]].year
            out[y] = out.get(y, 0) + 1
    return out


def J(res, lo, hi, lam_bp) -> tuple:
    """J = g - 0.5*MDD - (lam/1e4)*events/yr on the window [lo, hi] (calendar indices) of a replay; NAV marked at closes.
    g = annualised log growth from the close of lo-1 (or lo for a window starting at the replay start) to the close of hi."""
    nav = res.nav
    a = max(lo - 1, res.i0) - res.i0; b = hi - res.i0
    seg = nav[a:b + 1]
    days = max(b - a, 1)
    g = np.log(seg[-1] / seg[0]) * 365.25 / days
    mdd = float(np.max(1 - seg / np.maximum.accumulate(seg)))
    ev = events(res.fills, lo, hi)
    epy = ev / (days / 365.25)
    return g - 0.5 * mdd - lam_bp / 1e4 * epy, ev


def train_window(cal, b_lo) -> tuple:
    """(replay start, tail start, end=b-1, has_tail)."""
    end = b_lo - 1
    start = 0
    has_tail = (end - start + 1) >= K.MIN_TRAIN_FOR_TAIL
    tail = end - K.TAIL_DAYS + 1 if has_tail else start
    return start, tail, end, has_tail


def _n_nondefault(s: Settings, arm) -> int:
    d = Settings(K.DEFAULTS["top"], K.DEFAULTS["bot"], H_OF[K.DEFAULTS["h"]], _b2_default(arm))
    return sum(x != y for x, y in zip((s.top, s.bot, s.h, s.b2), (d.top, d.bot, d.h, d.b2)))


def _b2_default(arm):
    return K.B2_OPTIONS[K.B2_DEFAULT] if arm == "secondary" else None


def _pick(cands, default_key):
    """cands: [(grid order, key, J, events, nondefault)]. Highest J; a non-default needs J >= J_default + 0.02;
    ties: fewer non-default settings, then fewer events, then grid order."""
    dflt = next(c for c in cands if c[1] == default_key)
    ok = [c for c in cands if c[1] == default_key or c[2] >= dflt[2] + K.MARGIN_J]
    best = max(c[2] for c in ok)
    tied = [c for c in ok if c[2] == best]
    return sorted(tied, key=lambda c: (c[4], c[3], c[0]))[0]


def select_block(engine, cal, b_lo, lam_bp, arm="primary", drop=(), log=None):
    """Coordinate-wise selection for the block starting at b_lo, on in-sample replays from the warm-up start through
    b-1 (fills through the open of b-1; marked at the close of b-1), J on the 730-day tail (or the full window)."""
    start, tail, end, has_tail = train_window(cal, b_lo)
    cur = Settings(K.DEFAULTS["top"], K.DEFAULTS["bot"], H_OF[K.DEFAULTS["h"]], _b2_default(arm), tuple(drop))
    dims = [("top", [f"{s}_k{k}" for s in K.TOP_SUBSETS for k in K.KS], K.DEFAULTS["top"]),
            ("bot", [f"{s}_k{k}" for s in K.BOT_SUBSETS for k in K.KS], K.DEFAULTS["bot"]),
            ("h", [0, 1, 2], H_OF[K.DEFAULTS["h"]])]
    if arm == "secondary":
        dims.append(("b2", list(K.B2_OPTIONS.values()), _b2_default(arm)))
    for dim, opts, dflt in dims:
        cands = []
        for g, o in enumerate(opts):
            s = Settings(**{**cur.__dict__, dim: o})
            res = engine.run([(start, s)], start, end, start="cash", log_decisions=False)
            j, ev = J(res, tail, end, lam_bp)
            cands.append((g, o, j, ev, _n_nondefault(s, arm)))
            if log is not None:
                log.append(dict(block=str(cal[b_lo].date()), dim=dim, option=str(o), J=j, events=ev, tail=has_tail))
        pick = _pick(cands, dflt)
        cur = Settings(**{**cur.__dict__, dim: pick[1]})
    return cur, has_tail


def walk_forward(engine, cal, lam_bp, arm="primary", drop=(), log=None):
    """Per-block choices, then one continuous replay from the warm-up start (defaults during warm-up)."""
    bl = blocks(cal)
    choices = [select_block(engine, cal, lo, lam_bp, arm, drop, log) for lo, _hi in bl]
    return bl, choices


def stitched(engine, cal, bl, choices, arm="primary", start="cash", drop=(), fill_at="open"):
    warm = Settings(K.DEFAULTS["top"], K.DEFAULTS["bot"], H_OF[K.DEFAULTS["h"]], _b2_default(arm), tuple(drop))
    sched = [(0, warm)] + [(lo, Settings(**{**c.__dict__, "drop": tuple(drop)})) for (lo, _hi), (c, _t) in zip(bl, choices)]
    if start == "btc_oos":
        sched = [(bl[0][0], sched[1][1])] + sched[2:]
        return engine.run(sched, bl[0][0], bl[-1][1], start="btc", fill_at=fill_at)
    return engine.run(sched, 0, bl[-1][1], start="btc" if start == "btc" else "cash", fill_at=fill_at)


def oos_returns(res, cal, bl) -> np.ndarray:
    """Daily log returns of tradable-NAV between consecutive closes of the OOS days (3,164 days -> T = 3,163)."""
    lo, hi = bl[0][0], bl[-1][1]
    nav = res.nav[lo - res.i0: hi - res.i0 + 1]
    return np.diff(np.log(nav))
