"""Test helper for (c) identity (Auditor 8:09 PM ruling, D-3 option A): runs the LIVE src/run_v5.py refit loop body
(sample, VARIANTS cycle_only transform, evaluate = its fork Pool over _ev, objective on the year-end snapshot, top TOPK,
ensemble, 3-dp rounding of sched_rows) on a FIXTURE raw dict passed as a pickle. Run by path in a child process with
sys.argv set as for `python src/run_v5.py 400 42` because importing run_v5 reads sys.argv. Never used on real data:
it refuses any raw dict not tagged fixture=True. argv: <in.pkl> <out.pkl>"""
import pickle, sys
from pathlib import Path
inp, outp = sys.argv[1], sys.argv[2]
with open(inp, "rb") as fh:
    job = pickle.load(fh)
if job.get("fixture") is not True:
    raise SystemExit("refused: identity child runs on fixtures only")
sys.argv = ["run_v5.py", str(job["n"]), str(job["seed"])]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np, pandas as pd  # noqa: E402
import run_v5 as RV  # noqa: E402
from engine import Engine  # noqa: E402
from strategy_v5 import compute_v5  # noqa: E402
from optimize import objective  # noqa: E402

raw = job["raw"]
P = RV.build_panel_v5(raw)
E = Engine(P, lt_rule="age365")
RV._G["cb"] = (E, compute_v5(P))
last = E.dates[-1]
snaps = sorted({pd.Timestamp(f"{y}-12-31") for y in range(RV.WF_FIRST - 1, last.year)} | {pd.Timestamp("2021-12-31")})
key, tf = RV.VARIANTS["cycle_only (BTC<->cash)"]
params = [tf(p) for p in RV.sample(RV.N, job["seed"])]
evs = RV.evaluate([(key, p, RV.START, None, snaps) for p in params])
out = {}
for y in job["cuts"]:
    cut = pd.Timestamp(f"{y-1}-12-31")
    objs = np.array([objective(**{k: e["snapshots"][cut][k] for k in ("after_tax", "years", "trades", "maxdd")}) for e in evs])
    top = np.argsort(-objs)[:RV.TOPK]
    ch = RV.ensemble([params[j] for j in top])
    out[y] = {"objs": objs, "top": top, "ensemble": ch,
              "row": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in ch.items()}}
with open(outp, "wb") as fh:
    pickle.dump({"out": out, "n_params": len(params), "data_last_day": str(last.date())}, fh)
