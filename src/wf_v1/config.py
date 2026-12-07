"""Frozen constants and the single input allow-list (plan v17 sections 3-6, 9, 12). Values are copied from the plan
text; none is tuned here. Paths are repo-relative. A pin whose sha256 is None is an OPEN PLACEHOLDER and may not be read
(io.read_pinned refuses it); open_placeholders() lists them so CODE FROZEN cannot be appended while any is open."""
from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN_PATH = "research/WALKFORWARD_FULLHISTORY_PREREG_DRAFT_2026-12-06.md"
PLAN_SHA = "6f347c91a6f5a166fa1b754e6c6d041990824567e5551d1af2e04ccc3b05499e"
MANIFEST_PREFIX = "WF"                      # the plan's manifest records are prefixed 'WF ' (L58 FROZEN, L59 amendment)
H026_SPEC = ("research/H-026_LEVERAGE_EXHAUSTION_SPEC_v1.0_2026-12-06.md",
             "612a21911f71ed9c4457efec0ea032c8502107125a38384e3c55119298799468")
AUDITOR_RULINGS_MEMO = ("audits/walkforward-v17-freeze-check-and-rulings-2026-12-06.md",
                        "1883eec412d842aa6721587dbce4528ab06d339898831b8dcff8aae2954bd6d3")

PIN_DIR = "history/pins/walkforward_20261206"
SNAP = "history/snapshots/cs_v02_frozen"

# ------------------------------------------------------------------ the allow-list (name -> (path, sha256, timeframe))
# timeframe: "daily", "hourly", "8h" (funding prints), "meta" (no price series). G-NOMIX keys on it.
PINS = {
    "plan": (PLAN_PATH, PLAN_SHA, "meta"),
    "candle_manifest": (f"{PIN_DIR}/candle_pin_manifest.csv", "6f52758607dd2a9285da85a181d36d0454c3b0dade99e3273d6cf6dbbbebe09b", "meta"),
    "pins_readme": (f"{PIN_DIR}/PINS_README.md", "46eef8411a718f5eabfed8f519729ac8b08065f79f4ef57cfd110c70a1b46b99", "meta"),
    "fill_session_pin": (f"{PIN_DIR}/fill_price_session_pin.json", "7ec019e72cabb7545a52025cb33af90599418480ce5d21dc73e999d9294ba3b4", "meta"),
    "universe_asof_daily": (f"{PIN_DIR}/universe_asof_daily.csv.gz", "dd3411ae63a5c05e7e753d099c2f65d4f83407214406e2e1ba9ac80320de1d51", "meta"),
    "universe_asof_intervals": (f"{PIN_DIR}/universe_asof_intervals.csv", "1cfc2684bd595a7968f3a76601ea2c543b930b19b20d4bc3e44a7fb633acef3c", "meta"),
    "coinmetrics_BTC": (f"{SNAP}/coinmetrics_BTC.csv", "959515ecc2855da9a9cdca99a1491597ded7f0e28a88dca313390995e97d2b90", "daily"),
    "coinmetrics_BTC_cycle": ("history/snapshots/wm_v15_code_frozen/coinmetrics_BTC_cycle.csv", "c0ded0573398f5d477fb77ad0dcf65f592eedcef0b963a52cc86f24bfccd25fa", "daily"),
    "fear_greed": ("history/snapshots/wm_v15_code_frozen/fear_greed.csv", "48c8e064e8a508548e1a47a7ce151aa16e9b81d83db529b97ece1c9c44cb64b4", "daily"),
    "dtb3": (f"{SNAP}/fred_DTB3.csv", "2dafbb8e5c7c8e51074a3efbf29842ac752a459de1dc9e27a54a9662fa9f0412", "daily"),
    "funding_deribit_daily": (f"{SNAP}/funding_deribit_BTC_daily.csv", "09e7fdd029839fa4e406dd25864976de775eca2b1ba31c2084cc4b64685b0886", "daily"),
    "v5_schedule": ("results/v5/walkforward_schedules.csv", "832db603889706271f87dc49d5b9bd9c78560a781eb4d99fd9661a7a3916bf02", "meta"),
    # DE pins of 2026-12-06 ~6:58 PM CT (Auditor ruling (ii)); cut on bar ts < 2026-11-29 00:00 UTC
    "wf_inputs_readme": (f"{PIN_DIR}/WF_V17_INPUTS_README.md", "55415c013cf43aebf6534d02f7f74b4641f81166842877c8176c0223783beac6", "meta"),
    "wf_inputs_manifest": (f"{PIN_DIR}/PIN_MANIFEST_wf_v17_inputs.csv", "74cb50f5266e8587b00ad0b6e2f2cdbbe38e8c6820e2581f9fd30b7390aef419", "meta"),
    "e3_vision_btc_1h": (f"{PIN_DIR}/binance_vision_usdt_BTC_1h.parquet", "db0e37c52b7f79c23a9eeb7ad51e04c03600e24c4ae036d3be468775e4e7292a", "hourly"),
    "e3_coinbase_btc_1h": (f"{PIN_DIR}/coinbase_BTC_1h.parquet", "2cfdcdc77e59073e699d6911ecded3854418b3a7b022e2dfcabb1046408fddf4", "hourly"),
    "funding_binance": (f"{PIN_DIR}/funding_binance_BTCUSDT.parquet", "24f9a7915e40a385fbb2443413d6c9be867481be1a0b0be54431693bb7d7cde2", "8h"),
    "binance_metrics": (f"{PIN_DIR}/binance_metrics_BTCUSDT.parquet", "8b8e6da5617398e4a425f91a8ad2d443d922138ef2792bbb49ebe14eeb8e5e3a", "hourly"),
    "kraken_liq": (f"{PIN_DIR}/kraken_liq_BTC.parquet", "54a28cf2105aa7f777372d86ee09d8ba21cbafcd6a8db3903ad13612948f5365", "daily"),
    "stablecoin": (f"{PIN_DIR}/stablecoin_total_supply.parquet", "d8b6e3a2a5da8944d19331eb4d37334206450dedc43c0044703596a4a019fb52", "daily"),
    # DE addendum 1 (2026-12-06 ~7:12 PM CT): the four USDT/USD hourly legs of the E3 premium's U median
    # (src/edge_v1.py usdt_rate: clip 0.8-1.2 per leg, median over the legs present at that hour, skipna; no fill).
    # bitstamp: 1,301 missing hours in 948 spans (WF_V17_USDT_GAPS.csv), not filled; kraken: 763 rows from 2026-10-28.
    "e3_usdt_coinbase_1h": (f"{PIN_DIR}/coinbase_USDT_1h.parquet", "420f43855f8039c006f65afdca1aecb21f299f8a1395548a236f6a4bd9d0f0ed", "hourly"),
    "e3_usdt_bitstamp_1h": (f"{PIN_DIR}/bitstamp_USDT_1h.parquet", "1e4847c91aeba221c2eea35d14abbcae43f03248877d2a10ca8f1182bfac4658", "hourly"),
    "e3_usdt_bitfinex_1h": (f"{PIN_DIR}/bitfinex_USDT_1h.parquet", "f65fdf8345ed3af79a08df2bb1d64653dd835b33c3bb0f85d0e675937b314aba", "hourly"),
    "e3_usdt_kraken_1h": (f"{PIN_DIR}/kraken_USDT_1h.parquet", "8c36a42b98d40b04fcddb9103fdd65e779aab2556f93dd9793fce79609be5c32", "hourly"),
    "wf_inputs_addendum1_readme": (f"{PIN_DIR}/WF_V17_INPUTS_ADDENDUM_1_README.md", "d03cb074b00e217aef305c889a027d8b043892768f2981729fd2ef1ccf2bbfb5", "meta"),
    "wf_inputs_addendum1_manifest": (f"{PIN_DIR}/PIN_MANIFEST_wf_v17_inputs_addendum_1.csv", "3eef29b2574fef3c7491768828698d4effd5f0170dd7fe004152d2bd16e77061", "meta"),
    "usdt_gaps": (f"{PIN_DIR}/WF_V17_USDT_GAPS.csv", "8cb059dd252f439e92db18f5b14123b47bc4dd1d9ff50628532ac5f396df41b9", "meta"),
}
USDT_PINS = ("e3_usdt_coinbase_1h", "e3_usdt_bitstamp_1h", "e3_usdt_bitfinex_1h", "e3_usdt_kraken_1h")
# sha sidecars the loader opens to cross-check each pin (sidecar path -> sidecar sha256; each names its pin's sha).
# Verified on disk by AV Quant 2026-12-06 ~7:20 PM CT. On the (ac) allow-list.
SIDECARS = {
    "history/pins/walkforward_20261206/PINS_README.md.sha256": "03214edcaea2eb890566ab786b3ee0de6f83d0613bfc3a6a3c8c98a33921425c",
    "history/pins/walkforward_20261206/PIN_MANIFEST_wf_v17_inputs.csv.sha256": "6d5ecff7baa3abeae37766c73e6bdae36cc349deba3ace14b4a11c2b8162d8d3",
    "history/pins/walkforward_20261206/PIN_MANIFEST_wf_v17_inputs_addendum_1.csv.sha256": "da3904e599b0440e6a64799e079bfb707ce4ce215b4211cf173945631464ad04",
    "history/pins/walkforward_20261206/PIN_MANIFEST_wf_v17_d3_inputs.csv.sha256": "d68928a3c2c2dc657d599bb43b8979b8f5bc4f0a1be12b6eba43832635c4df8f",
    "history/pins/walkforward_20261206/WF_V17_INPUTS_ADDENDUM_1_README.md.sha256": "831aee97bb457ffc1cc7b590917a0d7d4a6f5c3cb8bab9ed4b64d7bffed34d4e",
    "history/pins/walkforward_20261206/WF_V17_INPUTS_README.md.sha256": "cf66bd834814c07f6d3b557f13cedcf64b12a842f83b69636fbc16c969587ef8",
    "history/pins/walkforward_20261206/WF_V17_USDT_GAPS.csv.sha256": "70f73b5bd41a02937865ea09b543007fa009dc93a3e85d471c11c1598cfb2050",
    "history/pins/walkforward_20261206/binance_metrics_BTCUSDT.parquet.sha256": "3ef5b55142e39a5480a0ec52dffb0929697ccc4bd25f4bb3e2aa7c6792cba6c0",
    "history/pins/walkforward_20261206/binance_vision_usdt_BTC_1h.parquet.sha256": "aaff150f484990ad03e5dad75cd6dfd2f0296a5dc2283af0edf704d64f573902",
    "history/pins/walkforward_20261206/bitfinex_USDT_1h.parquet.sha256": "9db60b2f1abe4a79c26dee0bac3c26531edb19de23f6365de374c9ade7d3bc15",
    "history/pins/walkforward_20261206/bitstamp_USDT_1h.parquet.sha256": "74825c7680a6059e4484172af028a35153bec0cffb38bbdb77684c1098d6ca48",
    "history/pins/walkforward_20261206/candle_pin_manifest.csv.sha256": "fcd230e5750a0836361e28e6840bfaafe29cd87e31f193bac8f6cb8d08ce6add",
    "history/pins/walkforward_20261206/coinbase_BTC_1h.parquet.sha256": "ab549c167fa95e860c8df60971ad8f735a59bc3de741a1d2cb5fa188f6c1745b",
    "history/pins/walkforward_20261206/coinbase_USDT_1h.parquet.sha256": "198016985105fdf709cd73c102af457867f1c03e86f309e1630af8ce32c51e6c",
    "history/pins/walkforward_20261206/fill_price_session_pin.json.sha256": "e414e1ecc877f13564a79d3ae826ab568562d5739fb538c62776ae27ebde90d5",
    "history/pins/walkforward_20261206/fred_DGS10.csv.sha256": "2cf1cf2e0559b338287d50b3d9b4425cd94480b34430352e372bf01995174e1c",
    "history/pins/walkforward_20261206/funding_binance_BTCUSDT.parquet.sha256": "5a9306485e36f77a315e9dec765efafb3511949adf095828ad06ebbc91bdf69c",
    "history/pins/walkforward_20261206/kraken_USDT_1h.parquet.sha256": "3614b6320d4d8a501940f3d02363a79f249db958456e31f18f767364911a6d08",
    "history/pins/walkforward_20261206/kraken_liq_BTC.parquet.sha256": "1b906c782d584c30670308787da2d7465a1845998af9005fe85f81b97cc7d23d",
    "history/pins/walkforward_20261206/stablecoin_total_supply.parquet.sha256": "2817a03142340d03d5e41a791606abb9690facb5846cb325f23353cd939fd22d",
    "history/pins/walkforward_20261206/universe_asof_daily.csv.gz.sha256": "9002f1317bdb1dc8422102b4e2e70391d13746e41c0e84da1b7a4fe24f61eaed",
    "history/pins/walkforward_20261206/universe_asof_intervals.csv.sha256": "1a4eda475c22229b18e7bd7144d935be30b969d997fa1fa64a6fb4e7f0c8e665",
    "history/snapshots/cs_v02_frozen/coinmetrics_BTC.csv.sha256": "15c220166e1df3d21a8188175c5de785359cdd7ba5aa04ae1b760b3d9e8f1c40",
    "history/snapshots/cs_v02_frozen/fred_DTB3.csv.sha256": "f456d74502fbe04434536b989d6aea63adeb594e1c1887bd73b7e6e65c9bab39",
    "history/snapshots/cs_v02_frozen/funding_deribit_BTC_daily.csv.sha256": "ba57e54f549b348962b92dc5e6fa2705dde7171337aca0bcc5908d930a7165a2",
}
CANDLE_DIR = f"{SNAP}/universe"            # cb_<TICKER>.csv, each bound by the candle manifest (pin_file_sha256 + canon)

# never read on any replay path (plan 4, M16-1, G-NOMIX); io refuses these prefixes even if someone adds them to PINS
FORBIDDEN_PREFIXES = ("history/coinbase_", "history/universe/", "history/hourly/")

# MUST 3 (Auditor memo 1a455f24): wm_v15 files imported by wf_v1.stats.boot_p, frozen at MANIFEST L41 (WM CODE FROZEN
# v1.5). Listed by reference to L41 in the CODE FROZEN record; preflight refuses a sha drift.
WM15_FROZEN = {
    "src/wm_v15/__init__.py": "27cc874ddf793794d9e4f9d01b23cea9c36bf365256afed937b2168b6d8b7d72",
    "src/wm_v15/stats.py": "f346f04a3ed207b6038fe0b9f462c99f1d8dbff547f5f3b21b842edbce73ecf3",
    "src/wm_v15/constants.py": "6c300e20d68c02e086af1c91f834c13920af760a5ca17653646ed8f886f63855",
}
WM15_FROZEN_LINE = 41
# MUST 5: read-only governance inputs (not walk-forward data; they change when CODE FROZEN and ledger rows land)
GOVERNANCE_READS = ("prereg-registry/MANIFEST.jsonl", "prereg-registry/TRIAL_LEDGER.jsonl")
# code files a load or replay may open under src/ (the (ac) trace refuses any other src/ path)
CODE_ALLOW_DIRS = ("src/wf_v1/",)
CODE_ALLOW_FILES = tuple(WM15_FROZEN)
DELIST_TAG = "delist_haircut_close"      # tagged fill: closed to cash at last real close x (1 - DELIST_HAIRCUT)


# Kraken BTC liquidation zero days (DE addendum 1 (c): semantics undetermined). CODE FROZEN rule per AV Auditor memo
# audits/wf-v17-input-pins-addendum1-review-2026-12-06.md (sha bbba775e...) section 4: PRIMARY H-026c path uses the 22
# zeros AS RECORDED (numeric 0); adds 0 to N. One report-only sensitivity is named here, before any output exists:
# "treat the 22 as missing" (abstain that as-of day, skipped by later 30-day medians, nothing imputed); no ledger row,
# adds 0 to N, not in the pass set, never used to tune or rescue. A zero on any other date refuses (PinError).
KRAKEN_UNDETERMINED_ZEROS = ("2022-03-23", "2022-04-09", "2022-06-04", "2022-07-02", "2022-10-09", "2022-12-06", "2022-12-10",
                             "2022-12-24", "2022-12-29", "2023-01-03", "2023-07-09", "2023-07-29", "2023-08-12", "2023-08-26",
                             "2023-09-16", "2023-09-23", "2023-10-07", "2023-10-14", "2023-11-25", "2024-08-31", "2025-07-05",
                             "2025-12-13")
KRAKEN_ZERO_CLASS = {d: "real_zero" for d in KRAKEN_UNDETERMINED_ZEROS}               # PRIMARY: as recorded
KRAKEN_ZERO_SENS_MISSING = {d: "missing" for d in KRAKEN_UNDETERMINED_ZEROS}          # report-only sensitivity
KRAKEN_ZERO_SENS_NAME = "S-KZ: treat the 22 Kraken zeros as missing (report-only; no ledger row; adds 0 to N; not in pass set)"
KRAKEN_ZERO_LABEL = ("22 Kraken BTC liquidation days are recorded as 0; semantics undetermined; used as recorded; "
                     "not recoded to missing.")

# ------------------------------------------------------------------ D-3 adapter pins (Auditor 8:09 PM ruling, option A (a))
# Inputs of the pure v5 refit copy (wf_v1/d3_pure.py). Already-accepted pins are REUSED by name (D3_REUSE). The two D-3
# pins were filled from the DE's pin (shas verified on disk 2026-12-06): d3_fred_dgs10 7b5287ed… (16,934 rows through
# 2026-11-27, holiday blanks kept) and d3_input_manifest 3062518a… (487 rows). The DE confirmed funding_deribit_daily
# is the same series as live history/funding_deribit_BTC.csv on all 2,770 overlapping dates. The DE has sent these pins
# to the Auditor for review; they are not yet an accepted freeze.
D3_PINS = {
    "d3_fred_dgs10": ("history/pins/walkforward_20261206/fred_DGS10.csv",
                      "7b5287ed68d49093dc625f6562a128a5dec04a28adee8f77ae21ce8d86996fc7", "daily"),
    "d3_input_manifest": ("history/pins/walkforward_20261206/PIN_MANIFEST_wf_v17_d3_inputs.csv",
                          "3062518a2573711e16a80cba5a8e51f886b74b7ea6d277b36b0f566b058f68bd", "meta"),
}
PINS.update(D3_PINS)
# live run_v5 input -> accepted pin it is read from in D-3 (prices: candle manifest rows; universe: the as-of pins only)
D3_REUSE = {"history/coinbase_BTC.csv": "candle_manifest:BTC", "history/universe/cb_*.csv": "candle_manifest:<ticker>",
            "history/universe/coinbase_products.json": "universe_asof_intervals+universe_asof_daily",
            "history/fear_greed.csv": "fear_greed", "history/coinmetrics_BTC.csv": "coinmetrics_BTC",
            "history/funding_deribit_BTC.csv": "funding_deribit_daily", "history/fred_DTB3.csv": "dtb3",
            "history/coinmetrics_BTC_cycle.csv": "coinmetrics_BTC_cycle", "history/fred_DGS10.csv": "d3_fred_dgs10"}
D3_SEED, D3_N, D3_VARIANT = 42, 400, "cycle_only (BTC<->cash)"
D3_TOLERANCE = "EXACT"   # (c) declared in advance: bit-for-bit (objective arrays, top-10 indices, ensemble rows)

# The ten DE input pins, as listed by the two DE manifests (Auditor bbba775e: all ten ACCEPT WITH NOTES).
MANIFEST_PINS = {"wf_inputs_manifest": ("e3_vision_btc_1h", "e3_coinbase_btc_1h", "funding_binance", "binance_metrics",
                                        "kraken_liq", "stablecoin"),
                 "wf_inputs_addendum1_manifest": ("e3_usdt_coinbase_1h", "e3_usdt_bitstamp_1h", "e3_usdt_bitfinex_1h",
                                                  "e3_usdt_kraken_1h", "usdt_gaps")}

# per-series availability lags applied by the loader-side voters (plan 4; Auditor memo 6423fe79 MUST 2)
FUNDING_LAG_DAYS, OI_LAG_DAYS, KRAKEN_LAG_DAYS, STABLE_LAG_DAYS = 1, 2, 1, 2


def open_placeholders(pins=None, kraken_zero_class="__config__") -> list:
    pins = PINS if pins is None else pins
    out = sorted(k for k, (_p, s, _t) in pins.items() if not s)
    kz = KRAKEN_ZERO_CLASS if kraken_zero_class == "__config__" else kraken_zero_class
    if kz is None:
        out.append("KRAKEN_ZERO_CLASS")
    return out


# ------------------------------------------------------------------ calendar (plan 3)
DATA_START = "2015-07-20"
WARMUP_END = "2018-03-31"
OOS_START = "2018-04-01"
DATA_END = "2026-11-28"
T_RETURNS = 3163
N_BLOCKS = 35
TAIL_DAYS = 730
MIN_TRAIN_FOR_TAIL = 1095
START_NAV = 10000.0

# ------------------------------------------------------------------ costs and fills (plan 4, 6)
COST = 0.005                       # 0.5% per side (0.40% fee + 0.10% slippage)
LAMBDAS_BP = (0, 10, 25, 50)
PRIMARY_LAMBDA = 25
FILL_WAIT_BARS = 3                 # "else wait <= 3 bars, then cancel"
DTB3_LAG_BDAYS = 2

# ------------------------------------------------------------------ model constants (plan 5)
TRANCHE = 0.25
HOME_B = 0.50
SAME_ASSET_GAP_DAYS = 7
IDLE_QUIET_CLOSES = 30
RATIO_WINDOW = 200
ROTATE_CLOSES = 2
ELIG_REAL_CANDLES = 200
MARGIN_J = 0.02
H_LEVELS = (0, 1, 2)
DELIST_HAIRCUT = 0.50
DELIST_MISSING_BARS = 3
COSIGN_FNG_MAX, COSIGN_FNG_DAYS, COSIGN_FNG_LAG = 10, 14, 1
COSIGN_FUND_LOW_DAYS, COSIGN_FUND_LOOKBACK = 120, 14
COSIGN_FUND_FIRST = "2019-08-28"
MACRO_FNG_MAX, MACRO_MA, MACRO_SLOPE_LAG, MACRO_ROC_DAYS, MACRO_ROC_MAX = 20, 200, 20, 30, -0.15
# AMBIGUITY A-1 (open): plan 4 gives no F&G lag for the macro gate C1 (v5 uses 0, WM uses 1, the co-sign uses 1).
MACRO_FNG_LAG = 1
E3_LAG_H = 66
E3_SENS_LAGS_H = (1, 26, 38, 62)
FUNDING_MIN_HOURS = 20             # Deribit partial day (< 20 h) dropped
# B2 (secondary arm)
B2_MIN_B, B2_SEP = 0.50, 0.01

# voter availability (M-B6): 365 days of own inputs; explicit plan dates where given
VOTER_FIRST = {"E3": "2020-05-31", "H26b": "2021-09-01", "H26c": "2023-03-23", "V5T": "2019-01-01", "V5B": "2019-01-01",
               # AMBIGUITY A-2 (resolved by the M-B6 rule, flagged): price voters on BTC from 2015-07-20 + 365 days
               "TT": "2016-07-19", "SMA10": "2016-07-19", "PS": "2016-07-19", "W20": "2016-07-19"}

# ------------------------------------------------------------------ grid (plan 6) and ledger strings (plan 12)
TOP_SUBSETS = {"Ta": ("TT", "E3", "SMA10", "H26b", "V5T"), "Tb": ("TT", "E3", "H26b", "V5T"), "Tc": ("SMA10", "E3", "H26b", "V5T")}
BOT_SUBSETS = {"Ba": ("V5B", "H26c", "PS", "W20"), "Bb": ("V5B", "PS", "W20"), "Bc": ("V5B", "H26c", "PS")}
KS = (1, 2, 3)
DEFAULTS = {"top": "Ta_k2", "bot": "Ba_k2", "h": "H1", "b2": None}
B2_OPTIONS = {"B2_m0.10_K1": (0.10, 1), "B2_m0.10_K3": (0.10, 3), "B2_m0.20_K1": (0.20, 1), "B2_m0.20_K3": (0.20, 3)}
B2_DEFAULT = "B2_m0.10_K1"         # AMBIGUITY A-3 (open): plan 6 names no B2 default
SEARCH_SPACE_21 = [f"{s}_k{k}" for s in TOP_SUBSETS for k in KS] + [f"{s}_k{k}" for s in BOT_SUBSETS for k in KS] + ["H0", "H1", "H2"]
SEARCH_SPACE_25 = SEARCH_SPACE_21 + list(B2_OPTIONS)

OBJECTIVE = ("J = g - 0.5*MDD - (lambda/10000)*events_per_year; g = annualised log growth of tradable-NAV USD; "
             "event = one executed order of one asset on one day")
BLOCK_LENGTH = "calendar quarter (UTC)"
START_DATE = "2018-04-01"
TIE_BREAK = "fewer non-default settings, then fewer events, then grid order"


def costs_string(lam: int, arm: str = "primary") -> str:
    """The printed `costs` field of plan 12 for (arm, lambda), read from the pinned plan text (plan_text.py). It is not
    typed here: the printed P1-P4 string contains a word on the (ac)(5) static deny-list (AMBIGUITY A-4, flagged)."""
    from .plan_text import printed_rows
    for r in printed_rows():
        if r["arm"] == arm and r["lam"] == lam:
            return r["costs"]
    raise KeyError((arm, lam))


PROCEDURES = [  # (trial_id, arm, lambda, printed spec_hash)
    ("WF10-P1-lam0-primary", "primary", 0, "684c67fe8f3d9a245bc51069b77411d155aa398b2618d2f3370ac02f44c763aa"),
    ("WF10-P2-lam10-primary", "primary", 10, "479e1c630573be8813cb8366480f50808ed0c52663de676ca6e75f3e03261d91"),
    ("WF10-P3-lam25-primary", "primary", 25, "dbe95a08ebdf465cf2c955c70d706ad0e5ca0c00355bfbd4c4faf8644386a685"),
    ("WF10-P4-lam50-primary", "primary", 50, "5fac65d57a668660ef184bc142b89280ba89cdab184a72c3c0ae777d01e32550"),
    ("WF10-P5-lam25-secondary", "secondary", 25, "b33a2f511cc2630dfae46692e7db464c484fa4c2fa1a1045a9834b489219f9ae"),
]


def procedure_spec(arm: str, lam: int) -> dict:
    return dict(objective=OBJECTIVE, block_length=BLOCK_LENGTH, start_date=START_DATE, tie_break=TIE_BREAK,
                search_space=list(SEARCH_SPACE_25 if arm == "secondary" else SEARCH_SPACE_21), costs=costs_string(lam, arm))


def considered_ids() -> list:
    """The 51 CONSIDERED ids of plan 12, read from the pinned plan text (two ids contain deny-list words; A-4)."""
    from .plan_text import printed_considered_ids
    return printed_considered_ids()

# ------------------------------------------------------------------ statistics (plan 9)
SD_FLOOR = 0.235
BOOT = dict(draws=10000, block=30, seed=20261206)
OFFICIAL_N, OFFICIAL_BAR = 216, 1.2152      # checked against guards at test time; the runner reads N from the ledger

# ------------------------------------------------------------------ labeler (plan 8; scoring only)
ZIGZAG_X, ZIGZAG_X_SENS = 0.20, 0.30
NEAR_LOCAL, NEAR_CYCLE = (10, 0.05), (30, 0.10)
