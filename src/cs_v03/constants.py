"""Plan v0.3 constants. N and bars are never literals here: they come from research/cycle_signal_trials_v03.json (plan section 6)."""
from pathlib import Path
import math

ROOT = Path(__file__).resolve().parents[2]
PLAN = "research/CYCLE_SIGNAL_PLAN_v0.3.md"
TRIALS = "research/cycle_signal_trials_v03.json"
SNAP = ROOT / "history/snapshots/cs_v02_frozen"
MANIFEST = ROOT / "prereg-registry/MANIFEST.jsonl"
RESULTS = ROOT / "results/cs_v03"
DISCOVERY = ROOT / "audits/wm_split_v07/discovery_tokens.txt"
HOLDOUT_TOKENS = ROOT / "audits/wm_split_v07/holdout_tokens.txt"

# Records (prefix 'CS V03 ' so L46 'CS FROZEN' lookups are unaffected; plan sections 9.9, 9.14, 17)
REC_FROZEN, REC_OWNER, REC_CODE, REC_REVIEW = "CS V03 FROZEN", "CS V03 OWNER RUN OK", "CS V03 CODE FROZEN", "CS V03 CODE REVIEW OK"
REC_DECISION, REC_RUN = "CS ROUND DECISION", "CS V03 RUN"
L46_LINE_SHA = "69933b23059f42eff9f655e6e161a750710142468c4b28da663f40db0d43eabd"
L46_PLAN_SHA = "3ef03a3fc51ba075bd02f34fe35943d942c748d6e98bd82e8e027a121c4918a4"

# Windows (plan 2.4). Segment books start flat 100% BTC on the first day; nothing carries across (W-2).
DATA_START = "2015-07-20"
SEGMENTS = {"development": ("2016-07-18", "2020-05-10"),
            "proving": ("2020-05-11", "2024-04-19"),
            "holdout": ("2024-04-20", "2026-11-28")}
SEAL = "2024-04-19"                      # phase-1 physical truncation (W-1)
DATA_END = "2026-11-28"
LOCO = [("2020-05-11", "2021-11-08"), ("2021-11-09", "2022-11-09"), ("2022-11-10", "2024-04-19")]
WIKI_REGIME_SPLITS = ["2026-06-20"]                       # primary (plan 5.5)
WIKI_REPORT_SPLITS = {"2020-04-29": "phase1", "2025-03-20": "holdout", "2025-11-01": "holdout"}   # report-only rows (W-7)
WIKI_UNCORRECTED = ("2025-11-01", "2025-11-30")           # flagged in holdout tables (W-7)
FALSE_ALARM_TOP_ANCHORS = ["2021-04-13", "2021-11-08"]
HOLDOUT_TOP = "2025-10-06"
HOLDOUT_SELL_WINDOW = ("2025-07-08", "2025-11-05")

# Primary parameters (plan 3, 4, 4A, F); R2-k overrides replace exactly one of these.
BASE = dict(W_PCT=730, MIN_OBS=365, Q_TOP=0.90, Q_BOT=0.10, PERSIST=30, SMA_W=20, RS_W=26, ATH_DAYS=365, BACKSTOP=365,
            H=1.0 / 3.0, F_CUT=1.0 / 3.0, F_WIN=90, F_MIN=3, F_COVER_EXTRA=7, CVAL_SMA=200, FILL_LAG=2, LAG_EXTRA=0,
            COST=0.005, PRICE_ONLY_STEP_DENOM=2, F1_LEGS="peer_only", BUYBACK="backstop", ELIG_DAYS=365, WIKI_SPLITS=None)
LAGS = dict(cm=1, funding=1, wiki=2, llama=2)
DTB3_LAG_BDAYS = 2
USAGE_LIST = ["APT", "ARB", "BNB", "ETH", "OP", "SOL", "SUI", "TON", "XRP"]
HELD_COINS = ["ETH", "SOL", "LINK", "XRP", "TAO", "RENDER"]
EXCLUDE = {"USDC", "USDT", "DAI", "PYUSD", "EURC", "GUSD", "USDS", "USD1", "RLUSD", "WBTC", "CBBTC", "LSETH", "CBETH", "BTC"}
TAU = math.log(1.0 / (1.0 - 0.005) ** 2)                 # G5 one round trip (0.01003)
BOOT_DRAWS, BOOT_BLOCK, BOOT_SEED = 10_000, 30, 20261129
N_PLACEBO = 1000
import os as _os
N_JOBS = max(1, min(8, (_os.cpu_count() or 1)))   # placebo workers; results do not depend on this (per-copy seeds)
HOLM_ALPHA = 0.05
SD_FLOOR_YR = 0.235
FLOOR_ENTRIES, FLOOR_WEEKS = 30, 20
FALSE_ALARM_MAX = 0.50
VETO_B, VETO_C1 = -0.10, 0.10
SELECTABLE = ["E0-BTC", "P-BTC", "P-ALT", "RC"]          # also the tie order (simpler first; plan 9.12)
GATES = ["G1", "G2", "G3", "G4", "G5", "G6", "G7"]
NEIGHBOURHOOD = {  # report-only +/-1-step rows (NOT FOR SELECTION; those matching R2-1..R2-6 are selectable only via 9.12)
    "W_PCT-": {"W_PCT": 365, "MIN_OBS": 183}, "W_PCT+": {"W_PCT": 1095}, "Q-": {"Q_TOP": 0.85, "Q_BOT": 0.15}, "Q+": {"Q_TOP": 0.95, "Q_BOT": 0.05},
    "P-": {"PERSIST": 14}, "P+": {"PERSIST": 60}, "SMA-": {"SMA_W": 15}, "SMA+": {"SMA_W": 26}, "BS-": {"BACKSTOP": 180}, "BS+": {"BACKSTOP": 540},
    "H-": {"H": 1 / 6}, "H+": {"H": 1 / 2}, "FCUT-": {"F_CUT": 0.25}, "FCUT+": {"F_CUT": 0.40}, "FWIN-": {"F_WIN": 60}, "FWIN+": {"F_WIN": 120}}
SENSITIVITY = {"S-F1": {"FILL_LAG": 1}, "S-F2": {"FILL_LAG": 3}, "S-L1": {"LAG_EXTRA": 1}, "SLIP2": {"COST": 0.006}}


def params(**over):
    p = dict(BASE); p.update(over); return p


def n_returns(start: str, end: str) -> int:
    """T = number of daily returns = days - 1 (AA-10 W-6)."""
    import pandas as pd
    return (pd.Timestamp(end) - pd.Timestamp(start)).days
