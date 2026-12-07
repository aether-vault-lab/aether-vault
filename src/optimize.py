"""Random-search optimizer + honest selection (train/validate/holdout and walk-forward)."""
from __future__ import annotations
import multiprocessing as mp
import numpy as np
import pandas as pd
import config as C
from features import MARKET_FEATURES, GROUPS
from strategy import WeightedStrategy

DISCRETE = {"smooth": [1, 7, 21], "alt_max": [0.0, 0.1, 0.2, 0.3], "alt_top_k": [1, 2, 3],
            "step": [0.34, 0.5, 1.0], "tax_defer": [True, False],
            "min_agree": [1, 2, 3], "cooldown": [0, 7, 30]}
CONT = {"expo_base": (0.3, 1.0), "expo_slope": (0.2, 1.5), "expo_min": (0.0, 0.8),
        "alt_thresh": (-0.2, 0.6), "alt_regime_min": (-0.5, 0.5),
        "wa_trend200": (0, 1), "wa_mom90": (0, 1), "wa_rs_btc": (0, 1),
        "band": (0.03, 0.25), "defer_urgency": (0.2, 0.8), "rotate_margin": (0.1, 0.6)}


def sample_params(n, seed=42):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        p = {}
        for f in MARKET_FEATURES:  # sparse weights: 35% chance an indicator is switched off
            p[f"w_{f}"] = 0.0 if rng.random() < 0.35 else float(rng.random())
        for k, (lo, hi) in CONT.items():
            p[k] = float(rng.uniform(lo, hi))
        for k, opts in DISCRETE.items():
            p[k] = opts[int(rng.integers(len(opts)))]
        out.append(p)
    return out


def mask(p, allowed_groups, alts=True):
    q = dict(p)
    allowed = {f for g in allowed_groups for f in GROUPS[g]}
    for f in MARKET_FEATURES:
        if f not in allowed:
            q[f"w_{f}"] = 0.0
    if not alts:
        q["alt_max"] = 0.0
    return q


def objective(after_tax, years, trades, maxdd, start=C.INITIAL_CASH):
    cagr = (max(after_tax, 1e-9) / start) ** (1 / years) - 1
    return cagr - C.LAMBDA_TRADES * trades / years - C.LAMBDA_DD * maxdd


def ensemble(params_list):
    """Robust pick: mean of continuous params, mode of discrete ones, across the top candidates."""
    q = {}
    keys = params_list[0].keys()
    for k in keys:
        vals = [p[k] for p in params_list]
        if k in DISCRETE:
            q[k] = max(set(vals), key=vals.count)
        else:
            q[k] = float(np.mean(vals))
    for k in ("alt_top_k", "min_agree", "cooldown", "smooth"):
        q[k] = int(q[k])
    return q


# ---- parallel evaluation (fork shares the engine/features read-only) ----
_G = {}


def _init(engine, feats):
    _G["E"], _G["F"] = engine, feats


def _eval(args):
    p, start, end, snaps = args
    E, F = _G["E"], _G["F"]
    res = E.run(WeightedStrategy(F, E.assets, [(start, p)], E.dates), start, end, snapshots=snaps, record=False)
    years = (res["dates"][-1] - res["dates"][0]).days / 365.25
    return {"snapshots": res["snapshots"],
            "final": {"after_tax": res["after_tax_value"], "years": years, "trades": res["trades"], "maxdd": res["maxdd"]}}


def evaluate_many(engine, feats, params, start, end=None, snaps=(), procs=7):
    ctx = mp.get_context("fork")
    _init(engine, feats)
    with ctx.Pool(procs, initializer=_init, initargs=(engine, feats)) as pool:
        return pool.map(_eval, [(p, start, end, snaps) for p in params], chunksize=8)
