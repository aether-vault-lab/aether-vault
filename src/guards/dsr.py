"""Deflated-Sharpe bar. Same formula as src/cs_v03/stats.py (and audits/v6_gates.py): Bailey & López de Prado DSR.
Known values (SD_FLOOR_YR = 0.235): N=50, T=1,439 → 1.3647/yr; N=42, T=1,439 → 1.3488/yr.
Official N (Auditor WF counting ruling 2026-12-06 4:57 PM CT) = max(pre-plan base ledger N, TEAM_FLOOR=56) + plan grid + considered (cut-alternative) rows.
The floor applies to the pre-plan base only; PROCEDURE rows are never added before the floor. Per-block refits do not count.
Call bar_yr(N, T, sd_yr) for a raw N; official_bar_yr(base_n, T, grid_size=0, considered=0, sd_yr=SD_FLOOR_YR) for the official bar.
Known official examples (T=3,163): base≤56 + 26-point grid → N=82 → 1.1374/yr. N=169 → 1.1962 (sd 0.235), 1.6439 (sd 0.40), 2.1867 (sd 0.60).
All-data-tuned final weights get no statistical claim (see NO_STATISTICAL_CLAIM)."""
from __future__ import annotations
import math
from statistics import NormalDist

_N = NormalDist()
GAMMA = 0.5772156649015329
Z95 = 1.6448536269514722
SD_FLOOR_YR = 0.235
TEAM_FLOOR = 56
NO_STATISTICAL_CLAIM = "NO STATISTICAL CLAIM: all-data-tuned final weights"


def official_N(ledger_n: int, grid_size: int = 0, considered: int = 0) -> int:
    """max(pre-plan base N, 56) + plan grid + considered rows. ledger_n must be the BASE (seed + TRIAL rows), not base + PROCEDURE rows."""
    if not isinstance(ledger_n, int) or isinstance(ledger_n, bool) or ledger_n < 0:
        raise ValueError("ledger_n must be a non-negative int")
    g, c = int(grid_size or 0), int(considered or 0)
    if g < 0 or c < 0:
        raise ValueError("grid_size and considered must be >= 0")
    return max(ledger_n, TEAM_FLOOR) + g + c


def sr0_daily(N: int, sd_yr: float = SD_FLOOR_YR) -> float:
    if N <= 1:
        return 0.0
    s = sd_yr / math.sqrt(365)
    return s * ((1 - GAMMA) * _N.inv_cdf(1 - 1 / N) + GAMMA * _N.inv_cdf(1 - 1 / (N * math.e)))


def bar_daily(N: int, T: int, sd_yr: float = SD_FLOOR_YR) -> float:
    """Required daily SR: root of (SR - SR0) sqrt(T-1) / sqrt(1 + SR^2/2) = z95 (T = number of returns)."""
    if T <= 1:
        raise ValueError("T must be > 1")
    if not sd_yr or sd_yr <= 0:
        raise ValueError("sd_yr must be > 0")
    s0 = sr0_daily(N, sd_yr)
    lo, hi = 0.0, 1.0
    for _ in range(200):
        m = (lo + hi) / 2
        if (m - s0) * math.sqrt(T - 1) / math.sqrt(1 + m * m / 2) > Z95:
            hi = m
        else:
            lo = m
    return hi


def bar_yr(N: int, T: int, sd_yr: float = SD_FLOOR_YR) -> float:
    return bar_daily(N, T, sd_yr) * math.sqrt(365)


def official_bar_yr(ledger_n: int, T: int, grid_size: int = 0, considered: int = 0, sd_yr: float = SD_FLOOR_YR) -> float:
    return bar_yr(official_N(ledger_n, grid_size, considered), T, sd_yr)


def official_bar_daily(ledger_n: int, T: int, grid_size: int = 0, considered: int = 0, sd_yr: float = SD_FLOOR_YR) -> float:
    return bar_daily(official_N(ledger_n, grid_size, considered), T, sd_yr)
