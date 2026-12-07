# EXAMPLE portfolio files (fictional)

**Everything in this folder is EXAMPLE data.** The tickers, quantities, dollar amounts, order ids and
dates are made up to show the file formats a live advisory card would read. They are **not** anyone's
real holdings, balances or orders.

| File | What it shows |
|---|---|
| `holdings_EXAMPLE.csv` | Holdings by asset: quantity, staked flag, cost basis, acquired date |
| `open_orders_EXAMPLE.csv` | Open limit orders (example ids in the form `example-order-000N`) |
| `staking_EXAMPLE.csv` | Staked vs liquid quantity and unbonding days |

The public research code in this repository does not read portfolio files. The v17 walk-forward test
was built so that it **cannot** read a portfolio: its loader refuses portfolio paths, and
`tests/test_wf_v1_ac.py` checks that adding or removing a `portfolio/` folder leaves its output
byte-identical. Backtests start from a fixed $10,000, not from anyone's holdings.
