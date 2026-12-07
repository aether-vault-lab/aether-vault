"""Scoring-only zigzag labeler (plan 8). Never a feature, never in tuning or J (test b replaces it with garbage)."""
from __future__ import annotations
import numpy as np


def zigzag(close: np.ndarray, x: float = 0.20):
    """Confirmed swing extremes on daily closes: [(index, 'high'|'low', confirm index)]; unconfirmed tail dropped."""
    c = np.asarray(close, float)
    out, mode, ext_i = [], None, None
    for i, p in enumerate(c):
        if not np.isfinite(p):
            continue
        if ext_i is None:
            ext_i = i; continue
        e = c[ext_i]
        if mode in (None, "up"):
            if p > e:
                ext_i = i
            elif p <= e * (1 - x):
                out.append((ext_i, "high", i)); mode, ext_i = "down", i; continue
        if mode in (None, "down"):
            if p < c[ext_i]:
                ext_i = i
            elif p >= c[ext_i] * (1 + x):
                out.append((ext_i, "low", i)); mode, ext_i = "up", i
    return out


def hits(calls, extremes, close, days=10, pct=0.05):
    """A call (index, price) hits if within +-days of an extreme at a price within pct of its close."""
    n = 0
    for ci, px in calls:
        for ei, _k, _c in extremes:
            if abs(ci - ei) <= days and abs(px / close[ei] - 1) <= pct:
                n += 1; break
    return n
