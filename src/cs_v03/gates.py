"""Gates G1-G7, evidence floor, holdout veto, round-2 trigger and selection (plan 9.2, 9.4, 9.12; AA-10 W-3)."""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from . import constants as K, stats, books as B, event_windows as EW


def _ok(v) -> bool:
    """A gate passes only if it was evaluated to a real boolean True; None, NaN, missing or not built = not passed (plan 9.2, P-3)."""
    return isinstance(v, (bool, np.bool_)) and bool(v)


def active_log(nav, bh) -> np.ndarray:
    return np.diff(np.log(nav)) - np.diff(np.log(bh))


def seg_mask(dates, a, b):
    d = pd.DatetimeIndex(dates)[1:]
    return (d >= pd.Timestamp(a)) & (d <= pd.Timestamp(b))


def book_E_fills(name, r):
    if name == "P-ALT":
        return r["E_coin"], [dict(date=f["date"], side=f["side"], units=1.0, price=1.0) for f in r["fills"] if not f.get("delist")]
    if name == "RC":
        return r["E"], [f for f in r["fills"] if f.get("asset") == "BTC"]
    return r["E"], r["fills"]


PLACEBO_SEED_OFFSET = {"P-BTC": 1, "E0-BTC": 2, "P-ALT": 3, "RC": 4}


def _shift_start(w):
    return np.clip(w, 0.0, 1.0)


_CTX: dict = {}


def _rc_dest_factory(coins):
    syms = sorted(coins)
    cl = np.vstack([pd.Series(coins[s]["close"]).ffill().to_numpy() for s in syms])
    with np.errstate(divide="ignore", invalid="ignore"):
        VOL = pd.DataFrame(np.log(cl).T).diff().rolling(90, min_periods=60).std().to_numpy().T      # S x T, trailing only
    ELIG = np.vstack([np.asarray(coins[s]["eligible"], bool) & np.isfinite(coins[s]["close"]) for s in syms]) & np.isfinite(VOL)
    cache = {}

    def bins_at(i):
        if i not in cache:
            el = np.where(ELIG[:, i])[0]
            if len(el) == 0:
                cache[i] = (el, None, None)
            else:
                q = np.quantile(VOL[el, i], [0.2, 0.4, 0.6, 0.8])
                cache[i] = (el, q, np.searchsorted(q, VOL[el, i]))
        return cache[i]

    def dest(i, a, pick, rng_, _bins):
        """Volatility-matched random destination: same trailing-90d vol quintile among coins eligible at bar i."""
        if pick in ([0], [1]):
            return pick
        v = VOL[[d - 2 for d in pick], i]
        el, q, bb = bins_at(i)
        if len(el) == 0 or not np.all(np.isfinite(v)):
            return pick
        same = el[bb == np.searchsorted(q, float(v.mean()))]
        if len(same) == 0:
            same = el
        return [int(rng_.choice(same)) + 2]
    return dest


def _placebo_one(k):
    """Ending BTC units of placebo copy k. Each copy has its own generator default_rng([seed, k]) so the result
    does not depend on the worker count or order (determinism; plan 9.2 G6)."""
    name, seg, r, seed, p = _CTX["name"], _CTX["seg"], _CTX["r"], _CTX["seed"], _CTX["p"]
    rng = np.random.default_rng([seed, k]); o, c, rf, cal = seg["btc_open"], seg["btc_close"], seg["rf"], seg["dates"]
    if name in ("P-BTC", "E0-BTC"):
        t = B.placebo_random_dates(r["target"], rng) if k % 2 == 0 else B.placebo_block_shuffle(r["target"], rng)
        return float(B.run_levels(t, o, c, rf, p["COST"], p["FILL_LAG"])["units"][-1])
    if name == "P-ALT":
        sl, live = r["sleeves"], r["live"]; alt = {}
        for s in sorted(sl):
            w = sl[s]["w"]
            w2 = _shift_start(B.placebo_random_dates(w + 1.0, rng) - 1.0) if k % 2 == 0 else B.placebo_block_shuffle(w, rng)
            cs = seg["coin_paths"][s]
            alt[s] = B.run_sleeve(w2, cs["open"], cs["close"], o, c, p["COST"], p["FILL_LAG"])
        pooled, _ = B.pool(alt, live)
        return float(np.exp(pooled.sum()))
    if name == "RC":
        rr = B.run_rc(cal, o, c, r["score_btc"], r["coins"], rf, p, destinations=_CTX["dest"], rng=rng)
        return float(rr["units"][-1])
    raise ValueError(name)


def placebo_units(name, seg, r, n, seed, p, jobs=None):
    """Ending BTC units of n placebo copies (G6), computed in a fork pool of `jobs` workers (default K.N_JOBS)."""
    import multiprocessing as mp
    _CTX.clear(); _CTX.update(name=name, seg=seg, r=r, seed=seed, p=p)
    if name == "RC":
        _CTX["dest"] = _rc_dest_factory(r["coins"])
    jobs = K.N_JOBS if jobs is None else jobs
    if jobs <= 1 or n < 4:
        out = [_placebo_one(k) for k in range(n)]
    else:
        with mp.get_context("fork").Pool(jobs) as pool:
            out = pool.map(_placebo_one, range(n), chunksize=max(1, n // (jobs * 4)))
    return np.array(out, float)


def evaluate(seg: dict, trials: dict, p: dict, phase="round1", n_placebo=K.N_PLACEBO, draws=K.BOOT_DRAWS, seed=K.BOOT_SEED) -> dict:
    """All section 9.2 gates on round-1 proving (C3). Returns per-book gate dict, PASS flags and the evidence."""
    assert seg["segment"] == "proving"
    res = seg["books"]; bh = res["BH"]["nav"]; T = seg["T"]
    assert T == K.n_returns(*K.SEGMENTS["proving"]) or len(seg["dates"]) - 1 == T
    N = trials["N"]; bar_d = stats.bar_daily(N, T)
    act = {b: active_log(res[b]["nav"], bh) for b in K.SELECTABLE if b in res}
    pv = {b: stats.one_sided_p(a, draws=draws, seed=seed) for b, a in act.items()}
    hm = stats.holm(pv)
    v5 = {k: v["nav"][-1] for k, v in res.items() if k.startswith("v5-")}
    out = {}
    closes = pd.Series(seg["btc_close"], index=seg["dates"])
    st = pd.Series(seg["state"], index=seg["dates"])
    for b, a in act.items():
        g = {}
        tot = float(a.sum())
        g["G1"] = bool(tot > 0 and hm[b]["reject"])
        sr = stats.sharpe_daily(a); lo, hi = stats.sharpe_interval90(a, draws=draws, seed=seed)
        g["G2"] = bool(sr >= bar_d)
        g["G3"] = bool(all(res[b]["nav"][-1] > x for x in v5.values())) if v5 else False
        loco = [tot - float(a[seg_mask(seg["dates"], x, y)].sum()) for x, y in K.LOCO]
        g["G4"] = bool(all(x > 0 for x in loco))
        E, fills = book_E_fills(b, res[b])
        ev = EW.score_book(pd.Series(E, index=seg["dates"]), fills, "proving", phase, closes, exposure_only=(b == "P-ALT"))
        g7 = [e for e in ev if e["g7"]]
        fa = EW.false_alarm_share(st) if b in ("P-BTC", "RC") else None
        g["G7"] = bool(all(e["hit"] for e in g7) and (fa is None or fa <= K.FALSE_ALARM_MAX))
        pl = placebo_units(b, seg, res[b], n_placebo, seed + PLACEBO_SEED_OFFSET[b], p) if n_placebo else np.array([])
        g["G6"] = bool(len(pl) and res[b]["units"][-1] > np.quantile(pl, 0.80))
        out[b] = dict(gates=g, active_log=tot, p=pv[b], holm=hm[b], sharpe_yr=sr * math.sqrt(365), sharpe_ci90=(lo, hi),
                      bar_yr=bar_d * math.sqrt(365), loco=loco, events=ev, false_alarm=fa,
                      placebo_q=(np.quantile(pl, [0.1, 0.5, 0.8, 0.9]).tolist() if len(pl) else None),
                      end_nav=float(res[b]["nav"][-1]), end_units=float(res[b]["units"][-1]))
    # G5 paired controls
    def pair(x, y):
        d = np.diff(np.log(res[x]["nav"])) - np.diff(np.log(res[y]["nav"]))
        gap = float(d.sum()); lb = stats.lower95(d, draws=draws, seed=seed) * len(d)
        return gap, lb, bool(gap > K.TAU and lb > 0)
    gp = pair("P-BTC", "E0-BTC")
    out["P-BTC"]["gates"]["G5"] = gp[2]; out["E0-BTC"]["gates"]["G5"] = not gp[2]
    better = "P-BTC" if res["P-BTC"]["nav"][-1] >= res["P-ALT"]["nav"][-1] else "P-ALT"
    gr = pair("RC", better)
    out["RC"]["gates"]["G5"] = gr[2]; out["P-ALT"]["gates"]["G5"] = bool(better == "P-ALT" and not gr[2])
    out["_pairs"] = {"P-BTC vs E0-BTC": gp, f"RC vs {better}": gr}
    # evidence floor (+ leave-the-largest-contribution-coin-out) for P-ALT and RC
    for b in ("P-ALT", "RC"):
        if b == "P-ALT":
            ent = [f for f in res[b]["fills"] if f["side"] == "buy"]
            c = res[b]["contrib"]; big = max(c, key=lambda s: abs(c[s])) if c else None
            rest = sum(v for s, v in c.items() if s != big); flip = bool(c) and (np.sign(rest) != np.sign(sum(c.values())))
        else:
            ent = res[b]["moves"]; lo = rc_lolo(seg, res, p); big, flip = lo["largest_coin"], lo["flip"]
        weeks = {pd.Timestamp(seg["dates"][e["i"]] if "i" in e else e["date"]).strftime("%G-%V") for e in ent}
        out[b]["floor"] = dict(entries=len(ent), weeks=len(weeks), largest_coin=big, lolo_flip=flip,
                               lolo_rule=("largest |contribution| to pooled active return" if b == "P-ALT" else
                                          "RC re-run without each held coin; largest = removal lowers cumulative active log return most"),
                               ok=bool(len(ent) >= K.FLOOR_ENTRIES and len(weeks) >= K.FLOOR_WEEKS and not flip))
    for b in K.SELECTABLE:
        gates = out[b]["gates"]
        out[b]["n_pass"] = sum(_ok(gates.get(x)) for x in K.GATES) + (_ok(out[b]["floor"]["ok"]) if b in ("P-ALT", "RC") else 0)
        out[b]["PASS"] = bool(all(_ok(gates.get(x)) for x in K.GATES) and (_ok(out[b]["floor"]["ok"]) if b in ("P-ALT", "RC") else True))
        lab = []
        if _ok(gates.get("G7")):
            lab.append("G7: HIT informativeness NOT EVALUATED (placebo hit-rate control not built)")
        if b == "P-ALT":
            lab.append("G7 exposure-only")
        out[b]["labels"] = lab
    return out


def rc_lolo(seg: dict, res: dict, p: dict) -> dict:
    """RC leave-the-largest-contribution-coin-out (plan 4A.5, 8 item 3, 9.12; AA-11 C-2). For each coin RC ever bought,
    re-run RC with that coin removed from the universe; delta = A_full - A_without (A = cumulative active log return vs BH).
    Largest = the coin with the largest delta (its removal lowers A most; ties: alphabetical). Flip iff sign(A_without_largest) != sign(A_full)."""
    r = res["RC"]; bh = res["BH"]["nav"]
    A = float(active_log(r["nav"], bh).sum())
    held = sorted({f["asset"] for f in r["fills"] if f["side"] == "buy" and f["asset"] not in ("BTC", "CASH")})
    if not held:
        return dict(largest_coin=None, flip=False, A_full=A, A_without=None, deltas={})
    deltas, without = {}, {}
    for s in held:
        sub = {k: v for k, v in r["coins"].items() if k != s}
        rr = B.run_rc(seg["dates"], seg["btc_open"], seg["btc_close"], r["score_btc"], sub, seg["rf"], p, seg["dates"])
        without[s] = float(active_log(rr["nav"], bh).sum()); deltas[s] = A - without[s]
    big = sorted(held, key=lambda s: (-deltas[s], s))[0]
    return dict(largest_coin=big, flip=bool(np.sign(without[big]) != np.sign(A)), A_full=A, A_without=without[big], deltas=deltas)


def score_S(ev: dict) -> int:
    """S(X) = sum over the four selectable books of gates passed on C3 (G1..G7, + floor for P-ALT, RC); max 30 (plan 9.12)."""
    return int(sum(ev[b]["n_pass"] for b in K.SELECTABLE))


def decide(ev_round1: dict, ev_r2: dict) -> dict:
    """Mechanical trigger, selection and final candidate (plan 9.12; AA-10 W-3)."""
    passing = [b for b in K.SELECTABLE if ev_round1[b]["PASS"]]
    S1 = score_S(ev_round1); S2 = {k: score_S(v) for k, v in ev_r2.items()}
    dec = dict(round1_pass_books=passing, trigger=not passing, S_round1=S1, S_round2=S2, k_star=None, adopted=False)
    if passing:
        dec.update(final=dict(config="round1", book=passing[0], status="PASS")); return dec
    order = sorted(S2, key=lambda k: (-S2[k], int(k.split("-")[1])))
    if order:
        dec["k_star"] = order[0]
    if dec["k_star"] and S2[dec["k_star"]] > S1:
        dec["adopted"] = True; ev = ev_r2[dec["k_star"]]; cfg = dec["k_star"]
    else:
        ev = ev_round1; cfg = "round1"
    pb = [b for b in K.SELECTABLE if ev[b]["PASS"]]
    if pb:
        dec["final"] = dict(config=cfg, book=pb[0], status="PASS" + (" (round 2, NON-BLIND to C3)" if cfg != "round1" else ""))
    else:
        best = sorted(K.SELECTABLE, key=lambda b: (-ev[b]["n_pass"], K.SELECTABLE.index(b)))[0]
        dec["final"] = dict(config=cfg, book=best, status="FAILED")
    return dec


HOLDOUT_CONSUMED = ("holdout CONSUMED at phase 3 for this and any future plan; no round, variant or re-run may follow "
                    "(plan 9.4, 9.12, 19; AA-11 Q3)")
DESCRIPTIVE = "DESCRIPTIVE, NOT A TEST (candidate FAILED C3)"


def holdout_veto(seg: dict, book: str, g7_passed: bool, draws=K.BOOT_DRAWS, seed=K.BOOT_SEED, status="PASS") -> dict:
    """Plan 9.4 rules on the final candidate (phase 3 only). A FAILED candidate is scored once, labelled DESCRIPTIVE."""
    assert seg["segment"] == "holdout"
    res = seg["books"]; a = active_log(res[book]["nav"], res["BH"]["nav"]); tot = float(a.sum())
    ub = stats.upper95(a, draws=draws, seed=seed)
    d = pd.DatetimeIndex(seg["dates"]); m = d >= pd.Timestamp(K.HOLDOUT_TOP)
    mdd_b = stats.maxdd(res[book]["nav"][m]); mdd_h = stats.maxdd(res["BH"]["nav"][m])
    E, fills = book_E_fills(book, res[book])
    sells = [f for f in fills if f["side"] == "sell" and pd.Timestamp(K.HOLDOUT_SELL_WINDOW[0]) <= pd.Timestamp(f["date"]) <= pd.Timestamp(K.HOLDOUT_SELL_WINDOW[1])]
    rules = dict(a=bool(tot < 0 and ub < 0), b=bool(tot <= K.VETO_B), c1=bool(mdd_b - mdd_h > K.VETO_C1), c2=bool(g7_passed and not sells))
    failed = str(status).startswith("FAILED")
    if failed:
        label = DESCRIPTIVE
    else:
        label = "dropped by the sealed holdout check" if any(rules.values()) else "not rejected by the sealed holdout check (never evidence)"
    return dict(active_log=tot, ub95_daily=ub, mdd_from_top=mdd_b, mdd_bh_from_top=mdd_h, sell_fills_in_window=len(sells),
                rules=rules, dropped=bool(any(rules.values()) and not failed), candidate_status=status, descriptive=failed,
                label=label, consumed=True, consumed_note=HOLDOUT_CONSUMED,
                barely=bool(not failed and not any(rules.values()) and 0 <= ub <= 1e-3))
