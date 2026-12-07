# Data: how to get it (nothing is bundled)

This public copy ships **no market data**. The v5 cycle model downloads its own inputs from free
public sources with the scripts in `src/`:

```bash
pip install -r requirements.txt
bash scripts/fetch_public_data.sh        # writes ./history/ (git-ignored)
```

| Data | Source | Key needed |
|---|---|---|
| Daily candles, Coinbase USD markets (including delisted) | Coinbase Exchange public API | no |
| Earlier history for coins that traded on Binance.US first | Binance.US public API | no |
| BTC on-chain cycle metrics (MVRV, supply, issuance, fees, hash rate) | Coin Metrics Community API | no |
| Fear & Greed index | alternative.me | no |
| BTC perpetual funding | Deribit public API | no |
| 3-month T-bill and 10-year yield | FRED | no |

## The v17 walk-forward engine

`src/wf_v1/` reads only inputs on a pinned allow-list (`src/wf_v1/config.py`), and it checks every
file against a recorded sha256. The pinned input files are **not** in this public copy, so a real-history
v17 run cannot be reproduced from this repository alone.

What **does** run here is the test suite. `tests/wf_v1_synth.py` builds a synthetic fixture repository
with random, seeded data in the same layout. That exercises the loader's allow-list, sha and sidecar
checks, the forbidden-path rules, the walk-forward loop, the truncation and poison tests, and the
statistics (bootstrap p, deflated Sharpe).

The pinned v17 inputs come from public market-data providers. They are left out because each
provider's redistribution terms have to be checked first.
