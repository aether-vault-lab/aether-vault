"""One segment, one configuration: votes -> books (plan 3, 4, 4A, 9.1). Features are warmed from data before the segment;
book state starts fresh on the segment's first day (W-2). The caller decides which segment may be computed (seal, W-1)."""
from __future__ import annotations
import numpy as np
import pandas as pd
from pandas.tseries.offsets import BDay
from . import constants as K, signals as G, books as B


def rf_daily(dtb3: pd.Series, cal) -> np.ndarray:
    """3-month T-bill, lag 2 business days, carried forward (plan 2.3); simple daily rate DTB3/100/365."""
    s = pd.to_numeric(dtb3, errors="coerce").dropna()
    s.index = s.index + BDay(K.DTB3_LAG_BDAYS)
    s = s[~s.index.duplicated(keep="last")]
    return (s.reindex(s.index.union(cal)).ffill().reindex(cal).fillna(0.0) / 100.0 / 365.0).to_numpy()


def check_seal(mk: dict, segment):
    """Label-level seal check, called by run_segment (AA-11 C-1). Named phase-1 segments need data labelled <= 2024-04-19;
    an explicit (a, b) window (tests, report rows) only needs data covering b. The physical check is data.assert_end in phase1."""
    if not isinstance(segment, str):
        if pd.Timestamp(mk["end"]) < pd.Timestamp(segment[1]):
            raise ValueError(f"data end {mk['end']} before segment end {segment[1]}")
        return
    end = pd.Timestamp(K.SEGMENTS[segment][1])
    if pd.Timestamp(mk["end"]) < end:
        raise ValueError(f"data end {mk['end']} before segment end {end.date()}")
    if segment != "holdout" and pd.Timestamp(mk["end"]) > pd.Timestamp(K.SEAL):
        raise RuntimeError("seal: phase-1 segments must be computed from data truncated at 2024-04-19")


def run_segment(mk: dict, segment: str, p: dict, books=("BH", "P-BTC", "E0-BTC", "E2-BTC", "P-ALT", "RC", "v5"),
                drop_btc=(), drop_coin=(), coin_subset=None, keep_paths=True) -> dict:
    check_seal(mk, segment)
    a, b = K.SEGMENTS[segment] if isinstance(segment, str) else segment
    cal_full = G.calendar(mk.get("start", K.DATA_START), b)
    first = int(cal_full.searchsorted(pd.Timestamp(a)))
    seg = slice(first, len(cal_full)); cal = cal_full[seg]
    bv = G.btc_votes(mk, cal_full, p, first, drop=drop_btc)
    state_full = G.btc_episodes(bv["k_top"], bv["k_bot"], first)
    btc = mk["btc"]
    bo = G.coin_real_open(btc, cal_full); bc = G.coin_real_close(btc, cal_full)
    o = bo[seg]
    c = pd.Series(bc).ffill().to_numpy()[seg]                    # valuation close (last real close); fills use real opens only
    rf = rf_daily(mk["dtb3"], cal)
    lag = p["FILL_LAG"]
    out = dict(segment=segment, dates=cal, T=len(cal) - 1, params=p, k_top=bv["k_top"][seg], k_bot=bv["k_bot"][seg],
               state=state_full[seg], votes={k: v[seg] for k, v in bv["votes"].items()}, btc_close=c, btc_open=o, books={})
    res = out["books"]
    res["BH"] = B.run_levels(np.ones(len(cal)), o, c, rf, p["COST"], lag, cal)
    ptgt = B.p_btc_targets(out["k_top"], out["k_bot"], out["state"], p, c, bv["up_event"][seg], out["votes"])
    if "P-BTC" in books:
        res["P-BTC"] = dict(B.run_levels(ptgt, o, c, rf, p["COST"], lag, cal), target=ptgt)
    if "E0-BTC" in books:
        t0 = B.e0_targets(out["votes"], p); res["E0-BTC"] = dict(B.run_levels(t0, o, c, rf, p["COST"], lag, cal), target=t0)
    if "E2-BTC" in books:
        t2 = B.e2_targets(ptgt, c); res["E2-BTC"] = dict(B.run_levels(t2, o, c, rf, p["COST"], lag, cal), target=t2)
    if "v5" in books and mk.get("v5"):
        for seed, lev in mk["v5"].items():
            L = pd.Series(lev, index=mk["v5_dates"]).reindex(cal).ffill().fillna(1.0).to_numpy()
            res[f"v5-{seed}"] = dict(B.run_levels(L, o, c, rf, p["COST"], lag, cal), target=L)
    if "P-ALT" in books or "RC" in books:
        coins = {s: df for s, df in mk["coins"].items() if s not in K.EXCLUDE and (coin_subset is None or s in coin_subset)}
        cc = {s: G.coin_real_close(df, cal_full) for s, df in coins.items()}
        co = {s: G.coin_real_open(df, cal_full) for s, df in coins.items()}
        elig = {s: G.eligible_mask(cc[s], p["ELIG_DAYS"]) for s in coins}
        F1 = G.f1_scores(cc, elig, p)
        F2 = G.f2_scores(mk.get("llama", {}), elig, cal_full, p)
        cv = {s: G.coin_votes(s, cc[s], bc, cal_full, p, first, state_full, F1.get(s), F2.get(s), drop=drop_coin) for s in coins}
        out["coin_votes"] = {s: dict(k_buy=v["k_buy"][seg], k_sell=v["k_sell"][seg], n=v["n"]) for s, v in cv.items()}
        if "P-ALT" in books:
            sl, live = {}, {}
            for s in coins:
                lv = elig[s][seg]
                if not lv.any():
                    continue
                w = B.sleeve_targets(cv[s]["k_buy"][seg], cv[s]["k_sell"][seg], cv[s]["n"], cv[s]["denom"], lv)
                r = B.run_sleeve(w, co[s][seg], cc[s][seg], o, c, p["COST"], lag, cal)
                r["w"] = w; sl[s] = r; live[s] = lv
                out.setdefault("coin_paths", {})[s] = dict(open=co[s][seg], close=cc[s][seg])
            pooled, contrib = B.pool(sl, live)
            units = np.exp(np.cumsum(pooled))
            Ew = np.zeros(len(cal)); cnt = np.zeros(len(cal))
            for s in sl:
                Ew += np.where(live[s], sl[s]["w"], 0); cnt += live[s]
            res["P-ALT"] = dict(units=units, nav=units * (pd.Series(c).ffill().to_numpy() / c[0]), pooled=pooled,
                                contrib=contrib, sleeves=sl, live=live, E_coin=np.where(cnt > 0, Ew / np.maximum(cnt, 1), 0.0),
                                fills=[dict(f, asset=s) for s in sl for f in sl[s]["fills"]])
        if "RC" in books:
            sb = G.ramp(out["k_bot"], 3) - G.ramp(out["k_top"], 4)
            rc_coins = {}
            for s in coins:
                v = cv[s]
                score = G.ramp(v["k_buy"][seg], v["n"], v["denom"]) - G.ramp(v["k_sell"][seg], v["n"], v["denom"])
                rc_coins[s] = dict(open=co[s][seg], close=cc[s][seg], score=score, eligible=elig[s][seg])
            res["RC"] = B.run_rc(cal, o, c, sb, rc_coins, rf, p, cal)
            res["RC"]["coins"] = rc_coins; res["RC"]["score_btc"] = sb
    if not keep_paths:
        for k in list(res):
            res[k].pop("sleeves", None)
    out["rf"] = rf
    return out
