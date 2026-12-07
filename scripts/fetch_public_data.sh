#!/usr/bin/env bash
# Fetch public market data for the v5 cycle model into ./history/.
# All sources are free public endpoints that need no API key:
#   Coinbase Exchange public candles, Binance.US public candles, Coin Metrics Community API,
#   alternative.me Fear & Greed, Deribit public funding history, FRED CSV downloads.
# No market data is bundled in this repository. Check each provider's terms before redistributing
# any downloaded data.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 src/fetch_data.py
python3 src/fetch_v5.py coinbase
python3 src/fetch_v5.py binanceus
python3 src/fetch_v5.py cm
echo "Done. Data is in ./history/ (git-ignored)."
