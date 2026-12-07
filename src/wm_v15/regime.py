"""Tier (a) market regime (plan section 3.1) and the B17/B18/HL1 delist-halt detection shared by the alt basket and the
book. Cross-sectional inputs use the evaluated (discovery) set only, on every path (the holdout path reuses this frozen
discovery-only series)."""
from __future__ import annotations
import numpy as np
import pandas as pd

from . import constants as K

RISK_OFF, BTC_LED, ALT_ROT = 0, 1, 2


def gap_and_detect(P, p) -> dict:
    """gap[t,j]: calendar days since the last real candle (0 on a real day; large before the first).
    detect[t,j]: True on a B17 detection day (the B17-th consecutive day without a real candle) outside the frozen
    exception stretches, or on an HL1 halt day (zero-volume row whose low is >= HL1 below the last real close).
    since_det[t,j]: a detection has fired since the last real candle (name is in a detected gap)."""
    nD, nA = P.C.shape
    idx = np.arange(nD)[:, None]
    last_real_i = np.where(P.real, idx, -10**9)
    last_real_i = np.maximum.accumulate(last_real_i, axis=0)
    gap = (idx - last_real_i).astype(float)
    gap[last_real_i < 0] = np.inf
    exc = np.zeros((nD, nA), dtype=bool)
    for a, (s, e) in K.GAP_EXCEPTIONS.items():
        if a in P.assets:
            j = P.assets.index(a)
            m = (P.dates >= pd.Timestamp(s)) & (P.dates <= pd.Timestamp(e))
            exc[m, j] = True
    det = (gap == p["B17"]) & ~exc
    with np.errstate(invalid="ignore"):
        halt = np.isfinite(P.zlow) & np.isfinite(P.lastc) & (P.zlow <= (1 - p["HL1"]) * P.lastc) & ~exc & np.isfinite(gap)
    detect = det | halt
    # since_det: any detection since the last real candle
    since = np.zeros((nD, nA), dtype=bool)
    for i in range(nD):
        if i:
            since[i] = (since[i - 1] | detect[i]) & ~P.real[i]
        else:
            since[i] = detect[i] & ~P.real[i]
    return dict(gap=gap, detect=detect, since_det=since)


def compute(P, sig, p, gd=None) -> dict:
    nD, nA = P.C.shape
    gd = gd or gap_and_detect(P, p)
    disc = (P.role == "disc")[None, :]
    age = (P.dates.values[:, None].astype("datetime64[D]") - P.listing[None, :]).astype(int)
    pma = P.feats["px_ma200"]
    # breadth (evaluated-set alts: age-eligible, real candle, defined px_ma200)
    ev = disc & P.listed & (age >= p["B10"]) & P.real & np.isfinite(pma)
    nb = ev.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        below = (ev & (pma < 0)).sum(axis=1) / np.maximum(nb, 1)
    breadth_def = nb >= p["R4"]
    breadth = np.where(breadth_def, below, np.nan)
    # USD direction
    n = int(p["R3"])
    bc = P.lastc[:, 0]
    btc30 = np.full(nD, np.nan); btc30[n:] = bc[n:] / bc[:-n] - 1
    end = np.where(P.real, P.C, np.where(gd["since_det"], (1 - p["B18"]) * P.lastc, P.lastc))
    alt30 = np.full(nD, np.nan)
    for i in range(n, nD):
        m = disc[0] & P.real[i - n] & P.listed[i - n]
        if m.any():
            alt30[i] = float(np.mean(end[i, m] / P.C[i - n, m])) - 1
    lead = alt30 - btc30
    # BTC confirmed sell-zone
    Sb, sc = sig["S"][:, 0], sig["scount"][:, 0]
    btc_sell = P.real[:, 0] & np.isfinite(Sb) & (Sb >= p["Z4"]) & (sc >= p["Z15"])
    v5c = np.asarray(P.ext["v5_cash"], dtype=bool)
    usd = np.isfinite(alt30) & np.isfinite(btc30) & (btc30 < 0) & (alt30 < 0)
    brc = breadth_def & (np.nan_to_num(breadth) >= p["R1"])
    broad = usd | brc
    fallback = ~breadth_def & ~np.isfinite(alt30)
    risk_off = np.where(fallback, v5c, (v5c | btc_sell) & broad)
    code = np.where(risk_off, RISK_OFF, np.where(np.isfinite(lead) & (lead > 0), ALT_ROT, BTC_LED)).astype(np.int8)
    # risk-off conviction terms (plan 3.5): strength and confirmation
    strength = np.where(breadth_def, np.clip((np.nan_to_num(breadth) - p["R1"]) / (1 - p["R1"]), 0, 1), 1.0)
    confirm = np.where(usd & brc, 1.0, 0.5)
    return dict(code=code, risk_off=risk_off, btc_sell=btc_sell, breadth=breadth, breadth_n=nb, btc30=btc30, alt30=alt30,
                lead=lead, usd=usd, brc=brc, fallback=fallback, v5_cash=v5c, ro_strength=strength, ro_confirm=confirm,
                age=age, **gd)
