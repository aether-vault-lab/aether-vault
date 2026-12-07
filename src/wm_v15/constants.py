"""Frozen constants of WHOLE_MARKET_PLAN_v1.5.md. Every value cites the plan line (1-based line numbers of the 0444 file
sha256 30a1bb27...0cde65). Nothing here is tuned; the only searched knobs are Z4 and Z10 on GRID (plan L736)."""
from __future__ import annotations
import math

PLAN_PATH = "research/WHOLE_MARKET_PLAN_v1.5.md"
PLAN_SHA256 = "30a1bb27634b3b49c86436a3197cbe05e4bcb7512972b46ad73c48076d0cde65"

# ---- dates (plan L443-444 W_CUT / W_PC; L322 B1; L724-747 windows; L781 veto; L37 manifest veto_window)
DATA_START = "2015-07-20"
DATA_END = "2026-11-28"            # last complete UTC daily candle at FROZEN (L37 veto_window; L39 run_rules); hard cutoff
W_CUT = "2024-06-30"               # selection-window cutoff, inclusive (W_CUT)
VETO_START = "2024-07-01"          # cutoff + 1 (not a knob)
WINDOWS = {"A": ("2019-01-01", W_CUT), "B": ("2020-07-01", W_CUT)}   # B1 / W_PC .. W_CUT
COMMON_START = "2020-07-01"        # A-vs-B common period 2020-07-01..2024-06-30 (L745)
START_NAV = 10_000.0               # B1

# ---- per-window Arm MR grid (L736) and selection tie-break (L740)
Z4_GRID = (0.40, 0.50, 0.60)
Z10_GRID = (1, 2, 3)
BASELINE = (0.50, 2)
J_TIE_TOL = 1e-12
Z4_STEP, Z10_STEP = 0.10, 1

# ---- official N for DSR (plan L698: "2 windows x (9 MR + 1 MOM + 1 COMBO) = **22**"). Derived, then asserted.
N_WINDOWS = len(WINDOWS)
N_OFFICIAL = N_WINDOWS * (len(Z4_GRID) * len(Z10_GRID) + 1 + 1)
assert N_OFFICIAL == 22, "plan L698 fixes the official N at 22"
N_REFERENCE = {"N6": N_WINDOWS * 3, "N3": 3}            # reference only (L698)
N_FAMILY = 46_740 + 13 + 3 + 1 + 3 + 160 + 4 + 3 + 16   # report-only, r5-matching (plan section 5.4 table)
assert N_FAMILY == 46_943
N_FAMILY_R4BASE = 46_654 + 13 + 3 + 1 + 3 + 160 + 4 + 3 + 16
assert N_FAMILY_R4BASE == 46_857
DSR_BAR = 0.95
SR_SD_FLOOR_YR = 0.235              # plan L964 / audits/v6_gates.py convention
EULER_GAMMA = 0.5772156649
# illustrative bars printed in the plan (plan L213 recount and L964 item 16; manifest L37 "bars"); asserted by tests against our solver
PLAN_BARS = {(22, 2007): 1.158726, (22, 1460): 1.280082, (6, 2007): 1.007651, (6, 1460): 1.128960,
             (3, 2007): 0.902430, (3, 1460): 1.023708, (46_943, 2007): 1.695510, (46_943, 1460): 1.817067}

# ---- A-vs-B tolerance (L441, L747). The plan rounds 0.012036 to 0.012; manifest L37 'bars' states AB1 0.012036.
# We use the unrounded 0.012036 (the larger value, so ties-to-A are never narrower than either reading) and also report
# whether the decision would differ at 0.012 (INTERPRETATIONS I-2).
AB1 = -math.log((1 - 0.005 - 0.001) ** 2)
AB1_ROUNDED = 0.012

# ---- signal knobs (plan section 2.5 table L336-437; +-1 steps L372-499; formulas section 2.1-2.3)
P_DEFAULT = dict(
    T5=20,          # short-MA reclaim window (px_ma20)
    Z1=0.30,        # long-average / drawdown / roc30 scale
    Z2=15.0,        # RSI scale
    Z3=0.50,        # drawdown reference
    Z4=0.50,        # in-zone threshold (B and S) -- gridded
    Z5=1.5,         # ext100 centre (also sell already-moved cutoff)
    Z6=1.0,         # ext100 scale
    Z7=0.20,        # roc30 reference
    Z8=1.5,         # vol_z centre and confirmation cap
    Z9=1.5,         # vol_z scale
    Z10=2,          # buy confirmation k of 4 -- gridded
    Z11=10,         # volume lookback (closed real days)
    Z12=0.5,        # dry-up fraction
    Z13=20,         # divergence / higher-low window
    Z14=7,          # RS lookback
    Z15=1,          # sell confirmation k of 2
    Z16=-0.02,      # near-high test brk90 >= Z16
    Z17=0.05,       # stage early band
    Z18=0.15,       # stage already-moved band
    M1=70.0, M2=-50.0, M3=1.6, M4=75.0, M5=2.0, M6=2.5, M7=80.0, M8=75.0,
    M9=100.0,       # MOM clip bound (then /100)
    C1=0.20,        # COMBO bottom-quintile filter
    # non-signal knobs
    B8=0.05,        # participation cap (share of fill-day dollar volume)
    B9=3,           # bars without volume before an order cancels
    B10=180,        # listing-age floor (days)
    B13=0.0050,     # fee  (src/edge_v1.py L22 FEE)
    B14=0.0010,     # slippage dv30_med >= $50M  (src/edge_v1.py L23)
    B15=0.0030,     # slippage $5M..$50M
    B16=0.0100,     # slippage < $5M
    B17=3,          # delist/halt gap (consecutive calendar days without volume > 0)
    B18=0.50,       # delist haircut below last real close
    B19=0.0010,     # minimum trade, share of NAV
    CL1=200,        # real closes before a BUY
    CL2=30,         # real closes of score history before MR/COMBO entry
    HL1=0.15,       # halt: adverse high-low move on a zero-volume day
    RL1=10,         # re-list wait (calendar days with real volume)
    R1=0.70,        # breadth risk-off threshold
    R3=30,          # leadership lookback (days)
    R4=10,          # evaluated-set floor
    Q1=0.20, Q2=0.50, Q3=0.80, Q4=1.00, Q5=0.50,
    CB1=2.0,        # R-1 band factor
    TO1=365,        # Q-TO timeout (days)
    GM1=0.5, GM2=0.5, GM3=2, GM4=0.5, GM5=0.25,
)
LIQ_HI, LIQ_MID = 50e6, 5e6         # B14/B15/B16 tiers by dv30_med (src/edge_v1.py daily_cost_fn)

# ---- delist exception list (plan section 6.7 / section 7; research/TICKER_MAP_v1.md), never gap-exits
GAP_EXCEPTIONS = {"XRP": ("2021-02-26", "2021-12-23"), "BCH": ("2018-11-16", "2018-11-19"), "PLU": ("2025-12-19", "2025-12-22")}

# ---- merges (plan section 5.5 canonicalisation table): canonical -> (old, ratio old->new units)
MERGES = {"POL": ("MATIC", 1.0), "RENDER": ("RNDR", 1.0), "SKY": ("MKR", 23520.0)}

# ---- input pins (verified at load)
UNIVERSE_SHA = "9dd6221dab10bcd9b56e4ae813cd7fb379fb3f24e093a3ae6769738d754aa4c9"
DISCOVERY_SHA = "defca3e2b62b08c89755efe76bd11af1f98241f54866ee74b6f522074de959d9"
HOLDOUT_SHA = "9cbb83c12dfc836c87a55cef6021e78610529668488b85ad1826141a3ef60aa8"
BTC_SNAPSHOT_SHA = "53526be969aa22090f003450e73eb452384d442a053f138b6c4c82a47665c6e0"
N_DISCOVERY, N_HOLDOUT = 378, 94

# ---- bootstrap / tests (INTERPRETATIONS I-9)
BOOT_BLOCK = 30
BOOT_DRAWS = 10_000
BOOT_SEED = 20261129
HOLM_ALPHA = 0.05
FLOOR_ENTRIES, FLOOR_WEEKS = 30, 20

# ---- DESIGN.md section 8 cycle windows (as used by audits/v6_gates.py)
CYCLES = {"C3": ("2019-01-01", "2022-11-09"), "C4": ("2022-11-09", DATA_END)}
