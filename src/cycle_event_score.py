"""CYCLE_SIGNAL_PLAN v0.2.1 section 9.6: state-based event HIT/MISS scoring (R-4, R-5, R-7).

Pinned in the 'CS FROZEN' record before the rest of the cs_v021 code. Pure functions; no data loading, no market data.

E(d)   = the book's exposure to the asset at the close of day d (pd.Series indexed by daily dates, values in [0, 1]).
fills  = list of dicts {date, side ('sell'|'buy'), units (>0, asset units), price (fill price)} on the scored asset.
Tops:    W = [A - 90 d, A + 30 d]; HIT if E(A+30) <= (1 - 1/3) E(A-90) and VWAP(sells in W) >= 0.80 P_A;
         or (pre-window de-risk) E(A-90) <= (2/3) max E over [A-365, A-90), E(A+30) <= E(A-90) and
         VWAP(sells in [A-365, A-90)) >= 0.80 P_A.  E(A-90) = max E pre = 0 -> NOT SCORABLE (counts as MISS for G7).
Bottoms: W = [B - 60 d, B + 90 d]; HIT if E(B-60) < 1, E(B+90) - E(B-60) >= 1/2 (1 - E(B-60)) and VWAP(buys in W) <= 1.25 P_B;
         or (pre-window re-risk) E(B-60) - E_lo >= 1/2 (1 - E_lo) with E_lo = min E over [B-365, B-60), E(B+90) >= E(B-60)
         and VWAP(buys in [B-365, B-60)) <= 1.25 P_B.  Otherwise MISS (a fully invested book MISSes).
A window or bound edit after 'CS FROZEN' voids the record.
"""
from __future__ import annotations
import pandas as pd

TOP = dict(before=90, after=30, bound=0.80, step=1.0 / 3.0)
BOTTOM = dict(before=60, after=90, bound=1.25, step=0.5)
PRE_DAYS = 365
EPS = 1e-9
HIT, HIT_PRE_TOP, HIT_PRE_BOT, MISS, NOT_SCORABLE = "HIT", "HIT (pre-window de-risk)", "HIT (pre-window re-risk)", "MISS", "NOT SCORABLE"

# Validation / known-event / development anchors (coinbase_daily_close, research/cycle_anchors_v1.csv; plan 9.6 table)
ANCHORS = [
    dict(name="top_2017-12-16", kind="top", date="2017-12-16", close=19650.01, segment="development", g7=False),
    dict(name="bottom_2018-12-15", kind="bottom", date="2018-12-15", close=3183.00, segment="development", g7=False),
    dict(name="top_2021-04-13", kind="top", date="2021-04-13", close=63588.22, segment="validation", g7=False),
    dict(name="top_2021-11-08", kind="top", date="2021-11-08", close=67554.84, segment="validation", g7=True),
    dict(name="bottom_2022-11-09", kind="bottom", date="2022-11-09", close=15891.96, segment="validation", g7=True),
    dict(name="top_2025-10-06", kind="top", date="2025-10-06", close=124720.09, segment="known-event", g7=False),
]
COIN_ANCHORS = [  # report-only (plan 9.6 "Coins")
    dict(asset="SOL", kind="top", date="2021-11-06"), dict(asset="SOL", kind="bottom", date="2022-12-29"),
    dict(asset="SOL", kind="top", date="2025-01-18"), dict(asset="ETH", kind="top", date="2018-01-13"),
    dict(asset="ETH", kind="top", date="2021-11-08"), dict(asset="ETH", kind="top", date="2025-08-22"),
    dict(asset="LINK", kind="top", date="2024-12-15"),
]
SHIFTS = (-365, -180, 180, 365)


def _E_at(E: pd.Series, d: pd.Timestamp):
    s = E[E.index <= d]
    return float(s.iloc[-1]) if len(s) else None


def _vwap(fills, side, lo, hi):
    """Quantity-weighted average fill price of `side` fills with lo <= date <= hi (None if none)."""
    q = p = 0.0
    for f in fills:
        d = pd.Timestamp(f["date"])
        if f["side"] == side and lo <= d <= hi and f["units"] > 0:
            q += f["units"]; p += f["units"] * f["price"]
    return (p / q) if q > 0 else None


def score_event(E: pd.Series, fills, kind: str, anchor_date, anchor_close: float) -> dict:
    A = pd.Timestamp(anchor_date); P = float(anchor_close)
    c = TOP if kind == "top" else BOTTOM
    w0, w1 = A - pd.Timedelta(days=c["before"]), A + pd.Timedelta(days=c["after"])
    p0, p1 = A - pd.Timedelta(days=PRE_DAYS), w0 - pd.Timedelta(days=1)
    E0, E1 = _E_at(E, w0), _E_at(E, w1)
    pre = E[(E.index >= p0) & (E.index <= p1)]
    out = dict(kind=kind, anchor=str(A.date()), anchor_close=P, window=(str(w0.date()), str(w1.date())),
               bound=c["bound"] * P, E0=E0, E1=E1)
    if E0 is None or E1 is None:
        return dict(out, result=NOT_SCORABLE, reason="book not live over the window")
    if kind == "top":
        Epre = float(pre.max()) if len(pre) else E0
        vw = _vwap(fills, "sell", w0, w1); vpre = _vwap(fills, "sell", p0, p1)
        out.update(E_pre=Epre, vwap_window=vw, vwap_pre=vpre)
        if E0 <= EPS and Epre <= EPS:
            return dict(out, result=NOT_SCORABLE, reason="never exposed")
        if E1 <= (1 - c["step"]) * E0 + EPS and vw is not None and vw >= c["bound"] * P - EPS:
            return dict(out, result=HIT)
        if E0 <= (1 - c["step"]) * Epre + EPS and E1 <= E0 + EPS and vpre is not None and vpre >= c["bound"] * P - EPS:
            return dict(out, result=HIT_PRE_TOP)
        return dict(out, result=MISS)
    Elo = float(pre.min()) if len(pre) else E0
    vw = _vwap(fills, "buy", w0, w1); vpre = _vwap(fills, "buy", p0, p1)
    out.update(E_lo=Elo, vwap_window=vw, vwap_pre=vpre)
    if E0 < 1 - EPS and E1 - E0 >= c["step"] * (1 - E0) - EPS and vw is not None and vw <= c["bound"] * P + EPS:
        return dict(out, result=HIT)
    if Elo < 1 - EPS and E0 - Elo >= c["step"] * (1 - Elo) - EPS and E1 >= E0 - EPS and vpre is not None and vpre <= c["bound"] * P + EPS:
        return dict(out, result=HIT_PRE_BOT)
    return dict(out, result=MISS)


def is_hit(r: dict) -> bool:
    return r["result"] in (HIT, HIT_PRE_TOP, HIT_PRE_BOT)


def effective_window(close: pd.Series, kind: str, anchor_date, anchor_close: float) -> list:
    """Dates inside W on which the anchor-file close met the price bound (published from anchors alone)."""
    A = pd.Timestamp(anchor_date); c = TOP if kind == "top" else BOTTOM
    w = close[(close.index >= A - pd.Timedelta(days=c["before"])) & (close.index <= A + pd.Timedelta(days=c["after"]))]
    ok = w >= c["bound"] * anchor_close if kind == "top" else w <= c["bound"] * anchor_close
    return [str(d.date()) for d in w.index[ok.to_numpy()]]


def shifted(E, fills, kind, anchor_date, close: pd.Series) -> dict:
    """Shifted-anchor control: anchors moved by -365/-180/+180/+365 d, bound re-based on that day's close."""
    out = {}
    for s in SHIFTS:
        d = pd.Timestamp(anchor_date) + pd.Timedelta(days=s)
        px = close[close.index <= d]
        if not len(px):
            out[s] = NOT_SCORABLE; continue
        out[s] = score_event(E, fills, kind, d, float(px.iloc[-1]))["result"]
    return out
