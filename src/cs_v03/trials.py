"""Trials file loader and the N asserts (plan section 6; AA-10 W-3). Aborts before any market data is loaded on a mismatch."""
from __future__ import annotations
import json
from . import constants as K, stats


class TrialsError(RuntimeError):
    pass


def load(path=None) -> dict:
    p = K.ROOT / (path or K.TRIALS)
    d = json.loads(p.read_text())
    rows, h = d["rows"], d["header"]
    N = len(rows)
    groups = {}
    for r in rows:
        groups[r["group"]] = groups.get(r["group"], 0) + 1
    checks = [
        (N == h["N_DSR_expected"] == 50, f"N == 50 (got {N})"),
        (h["N_family_base"] + h["researcher_candidates"] + N == h["N_family_expected"] == 47_119, "N_family == 46,943 + 126 + N == 47,119"),
        (h["K"] == 24, "K == 24"),
        (groups == {"A": 15, "B": 14, "C": 4, "D": 3, "E": 1, "W": 5, "R": 8}, f"groups A15 B14 C4 D3 E1 W5 R8 (got {groups})"),
        ([r["id"] for r in rows if r["group"] == "B"] == [f"B{i}" for i in range(1, 15)], "trials B1..B14"),
        ([r["id"] for r in rows if r["group"] == "R"] == [f"R2-{i}" for i in range(1, 9)] == h["round2_list"], "round-2 list R2-1..R2-8 frozen"),
        (N - groups["R"] == h["N_round1_alone"] == 42, "round 1 alone N == 42"),
        (h["owner_parameters"]["PRICE_ONLY_STEP_DENOM"] == 2 and h["owner_parameters"]["F1_LEGS"] == "peer_only", "owner parameters"),
    ]
    for ok, msg in checks:
        if not ok:
            raise TrialsError("trials assert failed: " + msg)
    T = K.n_returns(*K.SEGMENTS["proving"])
    for n, want in h["formula_only_bars_yr"].items():
        got = round(stats.bar_yr(int(n), T), 4)
        if abs(got - want) > 1e-4:
            raise TrialsError(f"bar mismatch N={n}: code {got} vs header {want}")
    return dict(N=N, N_family=h["N_family_expected"], T=T, bar_yr=stats.bar_yr(N, T), bar_daily=stats.bar_daily(N, T),
                round2={r["id"]: r["override"] for r in rows if r["group"] == "R"}, header=h)
