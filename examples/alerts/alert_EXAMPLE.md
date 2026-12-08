# EXAMPLE ALERT: fictional, not a real alert or a real holding

This shows the layout of a live Aether Vault alert. Every coin, price, score and amount below is made up.

```
AV ALERT: ETH LADDER_TOUCH (EXAMPLE)
Recommend-only. No order was placed.

BOTTOM LINE
ETH's hourly low traded just under the model's first suggested buy rung, then closed the hour
back above it. The suggested add is small, so this does not change the position.

WHAT FIRED
- The hour's low touched buy rung R1 (a wick only; the hour closed above the rung).
- R1 lines up with three levels: a deep drawdown from the all-time high, a confirmed swing low,
  and a level relative to the 200-day average.
- Cancel the rungs if ETH closes a day below the ladder's invalidation price.

PRICE STRUCTURE
ETH is below a falling 200-day average and below its 50-day average. Buying a wick into a
falling trend is a low-confidence add: the rung is a value level, not a turn signal.

PEERS, BTC AND CASH
| Coin | Score |
|---|---|
| ETH  | weak |
| BTC  | weak |
| ETH  | weak |
| Cash | no drawdown risk |
Reason: nothing here favors ETH over BTC or cash right now.

BACKDROP AND RISKS
- BTC cycle model: leaning toward a bottom zone (untested).
- Fear & Greed: extreme fear. Source: https://alternative.me/crypto/fear-and-greed-index/
- Macro gate: risk-off, which cuts suggested alt sizing.

Recommend-only, untested decision support. Nothing was traded.
```
