"""Event scoring adapted to the v0.3 windows (plan 9.6; scoring rules unchanged in src/cycle_event_score.py, pinned in L46).
Anchors are assigned to segments by date; holdout anchors are refused unless the caller is phase 3 (W-1)."""
from __future__ import annotations
import pandas as pd
import cycle_event_score as S
from . import constants as K


class SealError(RuntimeError):
    pass


def segment_of(date) -> str | None:
    d = pd.Timestamp(date)
    for name, (a, b) in K.SEGMENTS.items():
        if pd.Timestamp(a) <= d <= pd.Timestamp(b):
            return name
    return None


ANCHORS = [dict(a, segment=segment_of(a["date"])) for a in S.ANCHORS]
G7_EVENTS = [a for a in ANCHORS if a["g7"]]
assert len(G7_EVENTS) == 2, "G7 needs exactly the two pre-registered events (2021-11-08 top, 2022-11-09 bottom); all([]) must never pass"
assert all(a["segment"] == "proving" for a in G7_EVENTS), "G7 events must sit in round-1 proving (C3)"


def anchors_for(segment: str, phase: str):
    if segment == "holdout" and phase != "holdout":
        raise SealError("holdout anchors requested outside phase 3")
    return [a for a in ANCHORS if a["segment"] == segment]


def score_book(E: pd.Series, fills, segment: str, phase: str, close: pd.Series | None = None, exposure_only=False):
    """Score every anchor in `segment`. exposure_only=True drops the VWAP price bound (used for P-ALT's pooled coin
    exposure, which has no BTC-comparable fill price; flagged in the interpretations)."""
    out = []
    for a in anchors_for(segment, phase):
        f = fills
        if exposure_only:
            px = a["close"] * (1.0 if a["kind"] == "top" else 1.0)
            f = [dict(date=x["date"], side=x["side"], units=1.0, price=px) for x in fills]
        r = S.score_event(E, f, a["kind"], a["date"], a["close"])
        r["name"], r["g7"], r["hit"] = a["name"], a["g7"], S.is_hit(r)
        if close is not None:
            r["effective_window_days"] = len(S.effective_window(close, a["kind"], a["date"], a["close"]))
            r["shifted"] = S.shifted(E, f, a["kind"], a["date"], close)
        out.append(r)
    return out


def false_alarm_share(state: pd.Series, anchors=K.FALSE_ALARM_TOP_ANCHORS) -> float | None:
    """Share of top-episode days with no top anchor within the following 365 days (G7 extra, P-BTC and RC)."""
    top = state[state == 1]
    if not len(top):
        return None
    A = [pd.Timestamp(a) for a in anchors]
    bad = sum(1 for d in top.index if not any(d <= x <= d + pd.Timedelta(days=365) for x in A))
    return bad / len(top)
