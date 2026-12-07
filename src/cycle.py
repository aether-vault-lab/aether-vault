"""v5 cycle layer: point-in-time BTC cycle top/bottom signals + hindsight ground truth (evaluation only).

All signals are computed from Coin Metrics Community daily data re-stamped +1 day (a value for day d
is used only from the end of day d+1), plus Fear&Greed / Deribit funding / exchange supply from v4.
Halving dates are protocol-scheduled (predictable months ahead from block height).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

HALVINGS = pd.to_datetime(["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20", "2028-04-15"])  # 2028 = projected

# Textbook thresholds as commonly published by the on-chain community (NOT fitted here).
# 'published' = year the indicator/threshold became public: hits before that year were in the
# designer's own sample, so only later hits are genuinely out-of-sample.
TOP_RULES = {
    "mvrv_z>7":        ("mvrv_z", ">", 7.0, 2019),
    "mvrv>3.7":        ("mvrv", ">", 3.7, 2018),
    "mayer>2.4":       ("mayer", ">", 2.4, 2017),
    "pi_cycle_cross":  ("pi_ratio", ">=", 1.0, 2019),
    "puell>4":         ("puell", ">", 4.0, 2019),
    "fng>=90":         ("fng", ">=", 90.0, 2018),
    "funding_ann>50%": ("funding_ann", ">", 0.50, 2019),
    "halving+365..560d": ("days_since_halving", "in", (365, 560), 2020),
}
BOTTOM_RULES = {
    "mvrv_z<0":        ("mvrv_z", "<", 0.0, 2019),
    "mvrv<1":          ("mvrv", "<", 1.0, 2018),
    "mayer<0.8":       ("mayer", "<", 0.8, 2017),
    "price<200wMA":    ("wma200_ratio", "<", 1.0, 2017),
    "puell<0.5":       ("puell", "<", 0.5, 2019),
    "fng<=10":         ("fng", "<=", 10.0, 2018),
    "funding_ann<-10%": ("funding_ann", "<", -0.10, 2019),
    "drawdown>75%":    ("dd_ath", ">", 0.75, 2015),
    "halving-600..-450d": ("days_to_halving", "in", (450, 600), 2020),
}

# graded versions used by the strategy: (signal, warm, hot) -> 0 at warm, 1 at hot (linear, clipped)
TOP_RAMPS = {"mvrv_z": (3.0, 7.0), "mvrv": (2.4, 3.7), "mayer": (1.6, 2.4), "pi_ratio": (0.85, 1.0),
             "puell": (2.0, 4.0), "fng": (75.0, 95.0), "funding_ann": (0.20, 0.60), "halving_top": (0.0, 1.0)}
BOTTOM_RAMPS = {"mvrv_z": (0.5, -0.3), "mvrv": (1.2, 0.85), "mayer": (0.95, 0.65), "wma200_ratio": (1.25, 0.9),
                "puell": (0.8, 0.45), "fng": (25.0, 8.0), "funding_ann": (0.0, -0.20), "dd_ath": (0.6, 0.8),
                "halving_bottom": (0.0, 1.0)}


def cycle_signals(cm: pd.DataFrame, ext: pd.DataFrame, index: pd.DatetimeIndex, asof=None) -> pd.DataFrame:
    """cm: raw Coin Metrics frame indexed by date. Returns point-in-time signals on `index`."""
    c = cm.copy()
    c.index = c.index + pd.Timedelta(days=1)          # publication lag
    if asof is not None:
        c = c[c.index <= pd.Timestamp(asof)]
    p = c["PriceUSD"]
    mcap, mvrv, sply = c["CapMrktCurUSD"], c["CapMVRVCur"], c["SplyCur"]
    rcap = mcap / mvrv
    s = pd.DataFrame(index=c.index)
    s["price_cm"] = p
    s["mvrv"] = mvrv
    s["mvrv_z"] = (mcap - rcap) / mcap.expanding(min_periods=365).std()
    s["realized_price"] = rcap / sply
    s["mayer"] = p / p.rolling(200, min_periods=200).mean()
    s["wma200_ratio"] = p / p.rolling(1400, min_periods=1400).mean()
    s["pi_ratio"] = p.rolling(111, min_periods=111).mean() / (2 * p.rolling(350, min_periods=350).mean())
    rev = c["IssTotUSD"] + c["FeeTotNtv"].fillna(0) * p
    s["puell"] = rev / rev.rolling(365, min_periods=365).mean()
    s["dd_ath"] = 1 - p / p.cummax()
    s = s.reindex(index.union(s.index)).ffill(limit=3).reindex(index)
    s["fng"] = ext["fng"]
    s["funding_ann"] = ext["funding_btc"].rolling(7, min_periods=5).mean() * 365
    d = index.to_series()
    last_h = d.apply(lambda x: HALVINGS[HALVINGS <= x].max())
    next_h = d.apply(lambda x: HALVINGS[HALVINGS > x].min())
    s["days_since_halving"] = (d - last_h).dt.days
    s["days_to_halving"] = (next_h - d).dt.days
    # graded halving-timing scores (ramps in/out over 60 days around the window)
    ds, dt = s["days_since_halving"], s["days_to_halving"]
    s["halving_top"] = np.clip(np.minimum((ds - 305) / 60, (620 - ds) / 60), 0, 1)
    s["halving_bottom"] = np.clip(np.minimum((dt - 390) / 60, (660 - dt) / 60), 0, 1)
    return s


def availability(sig: pd.DataFrame, rules: dict) -> pd.DataFrame:
    return pd.DataFrame({n: sig[c].notna() for n, (c, *_) in rules.items()}, index=sig.index)


def flags(sig: pd.DataFrame, rules: dict) -> pd.DataFrame:
    out = pd.DataFrame(index=sig.index)
    for name, (col, op, th, _) in rules.items():
        x = sig[col]
        if op == ">": f = x > th
        elif op == ">=": f = x >= th
        elif op == "<": f = x < th
        elif op == "<=": f = x <= th
        else: f = (x >= th[0]) & (x <= th[1])
        out[name] = f.fillna(False) & x.notna()
    return out


def ramps(sig: pd.DataFrame, table: dict) -> pd.DataFrame:
    out = pd.DataFrame(index=sig.index)
    for col, (warm, hot) in table.items():
        out[col] = ((sig[col] - warm) / (hot - warm)).clip(0, 1)
    return out


# ---------------- hindsight ground truth (for EVALUATION ONLY, never fed to strategies) ----------------
def zigzag(price: pd.Series, down=0.5, up=1.0):
    """Swing tops = peaks followed by >= `down` fall before a new high; bottoms = troughs followed by
    >= `up` rise (100% = doubling). Returns list of (date, price, 'top'|'bottom', swing_size)."""
    p = price.dropna()
    pts, mode = [], "find_top"
    hi_d, hi = p.index[0], p.iloc[0]
    lo_d, lo = p.index[0], p.iloc[0]
    for d, x in p.items():
        if mode == "find_top":
            if x > hi: hi, hi_d = x, d
            if x <= hi * (1 - down):
                pts.append([hi_d, hi, "top"]); mode = "find_bottom"; lo, lo_d = x, d
        else:
            if x < lo: lo, lo_d = x, d
            if x >= lo * (1 + up):
                pts.append([lo_d, lo, "bottom"]); mode = "find_top"; hi, hi_d = x, d
    # open (unconfirmed) last swing
    if mode == "find_bottom":
        pts.append([lo_d, lo, "bottom (unconfirmed, still forming)"])
    else:
        pts.append([hi_d, hi, "top (unconfirmed)"])
    for k in range(len(pts)):
        nxt = pts[k + 1][1] if k + 1 < len(pts) else p.iloc[-1]
        pts[k].append(round(nxt / pts[k][1] - 1, 3))
    return [tuple(x) for x in pts]


def event_study(sig_flags: pd.DataFrame, avail: pd.DataFrame, events: list, kind: str, rules: dict, start="2012-01-01",
                pre=120, post=30, merge_gap=30):
    """For each rule: which hindsight events it flagged in [event-pre, event+post] days, and how many
    separate firing episodes were false alarms (no event within that window)."""
    ev = [(d, px) for d, px, k, *_ in events if k == kind and d >= pd.Timestamp(start)]
    rows, hits_detail = [], []
    for name in sig_flags.columns:
        f = sig_flags[name][sig_flags.index >= start]
        on = f[f].index
        # episodes
        eps = []
        for d in on:
            if eps and (d - eps[-1][1]).days <= merge_gap:
                eps[-1][1] = d
            else:
                eps.append([d, d])
        n_hit, n_eval = 0, 0
        col, *_ = rules[name]
        for d, px in ev:
            win = f[(f.index >= d - pd.Timedelta(days=pre)) & (f.index <= d + pd.Timedelta(days=post))]
            av = avail[name][(avail.index >= d - pd.Timedelta(days=pre)) & (avail.index <= d + pd.Timedelta(days=post))]
            if not av.any():
                continue  # signal had no data yet for this event
            n_eval += 1
            fired = win[win].index
            if len(fired):
                n_hit += 1
                hits_detail.append({"rule": name, "event": kind, "event_date": d.date(), "event_price": round(px, 2),
                                    "first_flag": fired[0].date(), "days_from_event": (fired[0] - d).days,
                                    "last_flag": fired[-1].date(), "flag_days_in_window": len(fired)})
        false_eps = 0
        for a, b in eps:
            if not any((a <= d + pd.Timedelta(days=post)) and (b >= d - pd.Timedelta(days=pre)) for d, _ in ev):
                false_eps += 1
        rows.append({"rule": name, "kind": kind, "data_from": str(avail[name].idxmax().date()), "events_with_data": n_eval, "flagged": n_hit,
                     "episodes": len(eps), "false_alarm_episodes": false_eps,
                     "published": rules[name][3]})
    return pd.DataFrame(rows), pd.DataFrame(hits_detail)
