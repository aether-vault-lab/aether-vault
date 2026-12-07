"""AV Auditor helpers for v6 audit tests/gates (read-only; never writes to src/, history/ or results/).
Rebuilds the EXACT v6/v5 walk-forward schedules with the Quant's own code (run_v6.py logic), because
results/v6/walkforward_schedules.csv rounds every float to 3 decimals."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np
import pandas as pd
from data_v5 import load_raw_v5, build_panel_v5
from strategy_v6 import compute_v6, CycleV6Strategy
from strategy_v5 import CycleAltStrategy
from engine import Engine
from optimize import objective

MODELS = {"v5 cycle-only": CycleAltStrategy, "v6 cycle-only": CycleV6Strategy}


def exact_schedules(raw, seeds=(42, 1, 2), n=400, models=("v6 cycle-only",), wf_start="2019-01-01", return_evs=False):
    import run_v6 as R6, run_v5 as R5     # module import does not write files (main() is guarded)
    P = build_panel_v5(raw); E = Engine(P); V = compute_v6(P)
    R6._G["E"], R6._G["V"] = E, V
    last = E.dates[-1]
    snaps = sorted({pd.Timestamp(f"{y}-12-31") for y in range(R6.WF_FIRST - 1, last.year)} | {pd.Timestamp("2021-12-31")})
    out, evs_out = {}, {}
    for seed in seeds:
        base = [dict(p, alt_max=0.0) for p in R5.sample(n, seed)]
        cands = {"v5 cycle-only": base, "v6 cycle-only": R6.sample6(base, seed)}
        for model in models:
            params = cands[model]
            ens = R5.ensemble if model.startswith("v5") else R6.ensemble6
            evs = R6.evaluate([(model, p, R6.START, None, snaps) for p in params])
            sched = []
            for y in range(int(wf_start[:4]), last.year + 1):
                cut = pd.Timestamp(f"{y-1}-12-31")
                objs = np.array([objective(**{k: e["snapshots"][cut][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
                ch = ens([params[j] for j in np.argsort(-objs)[:R6.TOPK]]); ch["alt_max"] = 0.0
                sched.append((f"{y}-01-01", ch))
            out[(seed, model)] = sched
            evs_out[(seed, model)] = params
    return (out, evs_out, (P, E, V)) if return_evs else out


def run_sched(P, sched, start="2019-01-01", model="v6 cycle-only", V=None, end=None):
    V = compute_v6(P) if V is None else V
    E = Engine(P)
    return E.run(MODELS[model](V, E.assets, sched, P["index"]), start, end)
