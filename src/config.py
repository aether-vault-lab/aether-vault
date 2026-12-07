"""Central settings. Every number here is an assumption you can change; none is a result."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HIST = ROOT / "history"
RESULTS = ROOT / "results"

ASSETS = ["BTC", "ETH", "LTC", "BCH", "ETC", "XLM", "LINK", "ADA", "SOL", "DOGE", "AVAX", "DOT", "UNI"]

# Costs: Coinbase Advanced maker fee at low volume tier is ~0.40% (taker ~0.60%).
# A daily recommend-only system can use limit orders, so we assume maker + a slippage allowance.
FEE = 0.0040
SLIPPAGE = 0.0010

# US federal tax assumptions (top bracket + 3.8% NIIT, as in the user's old v3.0 manual).
ST_RATE = 0.37      # held <= 365 days
LT_RATE = 0.238     # held more than one year
# Long-term test (v6+): sale date >= buy date + 1 year + 1 day ("calendar", leap-day safe).
# v5 / v6.0 used day difference > 365 ("age365", one day early across Feb 29); Engine(lt_rule="age365") reproduces them.
LT_RULE = "calendar"
LOT_METHOD = "taxopt"   # 'fifo' or 'taxopt' (specific-lot ID: sell the lot with least tax per $ first)

INITIAL_CASH = 10_000.0
MIN_TRADE_FRAC = 0.005  # skip trades smaller than 0.5% of portfolio (except full exits)

# Point-in-time publication lags (calendar days) applied to external series.
# Value stamped day d becomes usable at the END of day d + lag.
LAGS = {
    "fng": 0,        # alternative.me stamps 00:00 UTC of day d, published at start of day d
    "mvrv": 1,       # Coin Metrics daily value for d is computed after d closes
    "funding": 0,
    "onchain_flows": 1,  # Coin Metrics exchange in/outflows & exchange supply for day d, computed after d closes
    "taker": 0,          # Binance.US daily candle taker-buy volume, complete at end of day d    # Deribit hourly funding for day d is realised during day d
    "fred": 2,       # FRED daily yields published the next business day (2 cal. days is conservative-ish; weekends ffilled)
}

# Optimization objective weights (user-tunable preferences)
LAMBDA_TRADES = 0.001   # after-tax CAGR penalty per trade per year
LAMBDA_DD = 0.20        # penalty per unit of max drawdown

# Period splits
BT_START = "2018-03-01"          # first day all core sources (prices, F&G, MVRV) exist with warm-up
TRAIN_END = "2021-12-31"
VAL_END = "2023-12-31"           # holdout = 2024-01-01 .. last date
WF_FIRST_YEAR = 2020             # walk-forward: trade 2020.. using params fit only on data before each year
