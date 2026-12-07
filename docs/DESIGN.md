# Aether Vault v5: design, written to walk through together

Last updated 2026-11-26, 11:30 PM ET. Every number in this document comes from code in `src/`, run on
data in `history/`, with outputs in `results/v5/`. Nothing here is estimated, assumed, or made up.
(The v4 design is archived at `results/DESIGN_v4_archive.md`.)

> **Model of record, 2026-11-29 ~12:35 PM CT (AV Coordinator; file edits only, nothing re-run).**
> v5 cycle-only (Section 8, `results/v5/`) remains the model of record and the benchmark every new idea must beat in the
> walk-forward no-lookahead backtest. v6.0, v6.1 and v6.2-rotation were vetoed by the AV Auditor (see CHANGELOG.md).
> v6.3 is pre-registration only (r4 unfinished, no FROZEN line, never run); it needs the owner's OK to run.
> Edge search v1 and v2 (Portfolio Manager, 2026-11-29, the owner-authorized) are null results: no candidate passed.
> AV Auditor verdict on both: ACCEPT WITH CAVEATS (`audits/edge-backtest-review-2026-11-29.md`,
> `audits/edge-backtest-v2-review-2026-11-29.md`); the null stands for the rules as tested and is not proof that no edge exists.
> Best candidate E3 (Coinbase-premium half-cash overlay) is not recommended: v2 from 2021-11-05, $10k to $14,460 vs
> same-engine BTC $9,871, bootstrap p 0.13, DSR 0.27 / 0.01. Simulated TA alert rules from 2022: $5,761 vs BTC $12,943.
> E3 and the other v2 books are tracked on paper only by `src/forward_holdout.py` (first evaluation 2027-05-29).
> Sources: `research/EDGE_BACKTEST_2026-11-29.md` (superseded), `research/EDGE_BACKTEST_v2_2026-11-29.md`, `results/edge_v2/`.

---
## 1. What we are trying to do

Beat simply holding Bitcoin, measured **after taxes**, in two ways:
1. **Cycle timing:** sell part of the BTC near cycle tops and buy it back near cycle bottoms, so the
   **number of BTC held grows** over time.
2. **Alt opportunities:** catch strong new coins early (e.g. SOL in 2020–21), take profit near
   blow-off peaks, and rotate back to BTC or cash.

The rules: every decision uses only data available on that day. Most days there is no trade. Every
trade has a written reason. The system recommends only and never touches an exchange.

---
## 2. Data (all free, all tested from this machine)

| Data | Source | History |
|---|---|---|
| Daily prices and volume, **478 non-stable Coinbase USD markets, including 86 delisted** (98 delisted among all 497 USD products, incl. 12 excluded stables/wrapped; delistings_v1.csv e5f3b72c) (survivorship-bias reduction) | Coinbase Exchange public API | BTC from 2015-07-20; each coin from its real listing date to its delisting |
| Earlier history for coins that traded on Binance.US before Coinbase (e.g. SOL from 2020-09-18 at $3.10) | Binance.US public API | 164 coins, from 2019-09 |
| BTC market cap, MVRV, supply, miner issuance, fees, hash rate, exchange in/outflows and balance | Coin Metrics Community API | 2010+ |
| Fear & Greed | alternative.me | 2018-02-01+ |
| BTC perpetual funding | Deribit | 2019-05-01+ |
| 3-month T-bill (cash yield), 10-year yield | FRED | decades |

**Derived for free:** realized cap = market cap ÷ MVRV, which gives realized price and MVRV-Z.
Puell multiple = (issuance + fees) ÷ its 365-day average.

**Not available here:**
- **Blocked:** Binance.com (HTTP 451), Bybit and BitMEX (403).
- **Needs a key:** Blockchair, Whale Alert, CryptoCompare (now needs a key).
- **Paid:** Coin Metrics whale-wallet cohorts, realized cap as a direct metric, and NVT.
- **Too short:** CoinGecko's free tier only covers 365 days.

**Limits:**
- Coins that were never listed on Coinbase or Binance.US are missing.
- SOL's 2020 history only goes back to its Binance.US listing.
- Coin Metrics exchange-flow history is restated after the fact.

---
## 3. Decision layers

### Layer 1: BTC cycle layer (mostly hold)
Each day, two scores between 0 and 1 are computed from point-in-time signals:

* **Top score** blends: MVRV-Z, MVRV, Mayer multiple (price ÷ 200-day average), the Pi-Cycle ratio
  (111-day average ÷ 2 × 350-day average), Puell multiple, Fear & Greed, funding rate, and halving
  timing (365–560 days after a halving).
* **Bottom score** blends: MVRV-Z, MVRV, Mayer, price ÷ 200-week average, Puell, Fear & Greed,
  negative funding, drawdown from the all-time high, and halving timing (450–600 days before the next
  halving).

Actions:
* **Scale out:** each time the Top score crosses a tier, sell one tranche (20–34% of the position),
  down to a floor.
* **Scale back in:** when the Bottom score crosses its threshold, buy back a tranche (or two tranches
  if the signal is strong).
* **Safety re-entry (optional):** if BTC climbs well above our average exit price while in an
  uptrend, buy back so a false top doesn't leave us out of a bull market.
* **Cooldown:** 7–30 days between cycle moves.

### Layer 2: alt opportunity layer
* **Eligibility:** a coin becomes eligible only after it has really traded for 30–90 days with
  enough dollar volume. Delisted coins are included; if a coin we hold disappears, it is sold at its
  last price.
* **Enter emerging leaders:** strength vs BTC over 30 and 90 days, plus a bonus for 90-day breakouts,
  provided the price is above its 50-day average and not already over-extended.
* **Exit when any of these happens:**
  * blow-off (price several times its 100-day average)
  * trailing stop
  * strength vs BTC fades (after a minimum holding period)
  * BTC Top score warns
* **Rotation:** swap the weakest holding for a clearly stronger leader, at most once every 30 days.
* Money freed from alts goes back to BTC, or to cash while Layer 1 is de-risked.

---
## 4. Backtest method (no lookahead)
* **Timing:**
  * Decisions are made after each day's close, using only data published by then. Coin Metrics
    data is used one day late, FRED two days late.
  * Orders fill at the **next day's open**, with a 0.40% fee plus 0.10% slippage.
  * Cash earns the T-bill rate.
* **Automated tests** (`tests/test_lookahead.py`, `tests/test_lookahead_v5.py`, all passing):
  * **Truncation:** at 15 dates, all 2,002 signal values equal what you get when building with data
    only up to that day.
  * **Scrambled future:** I scrambled all data after 6 dates. Every earlier decision and account
    value stayed identical.
  * The test **caught a real leak during development.** XRP's 2021–2023 delisting gap was being
    filled in, which let the model "know" XRP would be relisted. It is fixed: gaps longer than 3
    days are no longer filled.
* **Hindsight tops and bottoms** are used **only to grade** the model, never as inputs. They are
  defined as every BTC swing of at least 50% down and at least 100% up.

---
## 5. Tax model (US)
* Every buy creates its own lot, with fees added to the cost basis.
* Sells choose lots to cut tax: losses first, then long-term lots, short-term lots last.
* Held over 365 days = long-term, taxed at 23.8%; short-term at 37% (federal top bracket plus NIIT;
  no state tax).
* Short- and long-term gains are netted with loss carry-forward. Tax is paid from the account each
  January.
* "After-tax value" = everything sold on the last day and that year's tax paid, for buy-and-hold as
  well.
* **Per-trade tax** in the trade log is an estimate before annual netting. The **TAX PAYMENT** rows
  are the actual amounts paid.

---
## 6. Optimization and overfitting guards
* **Search:** random search, 400 settings per variant per seed, 3 seeds (42, 1, 2). Signal weights
  are sparse, and thresholds, tranches, floor, cooldown, re-entry and all alt settings vary.
* **Objective:** after-tax CAGR − 0.001 × trades/year − 0.2 × max drawdown.
* **Walk-forward:** settings for each year are refit every January 1st using only earlier data
  (from 2016-03-01). The pick is the average of the 10 best settings. Years are chained into one
  account. Main test: 2019 → today; the sample run starts 2020.
* **Static split:** train 2016-03 → 2021, choose on 2022–2023, holdout 2024 → today, run once.
* **References:**
  * buy-and-hold BTC
  * a **fixed textbook rule** (published thresholds, no fitting at all)
  * a **perfect-hindsight rule, which is UNATTAINABLE** and only shows the size of the gap
* **Honest limit:** BTC has had only about 3 full cycles since 2016. Any rule tuned on them is
  fitting a handful of events.

---
## 7. AV team (specialist bots)
| Bot | Job |
|---|---|
| **AV Coordinator** | Plans the work, versions every model (`model_vX.json` plus its results), weekly report |
| **AV Cycle Analyst** | Maintains the top/bottom signal library and the event study (hits, false alarms, lead times) |
| **AV Alt Scout** | Maintains the alt universe (listings, delistings, liquidity) and the emerging-leader and blow-off signals |
| **AV Whale Watcher** | Exchange flows, large-holder proxies; judges which paid whale feed (if any) is worth testing |
| **AV Researcher** | Proposes new hypotheses in a fixed template (signal, source, publication lag, expected sign) |
| **AV Data Engineer** | Downloads data, records sources and lags, decides free vs paid |
| **AV Auditor** | Skeptic: runs the lookahead tests, flags restated data and overfitting; can veto |
| **AV Quant** | Runs walk-forward, holdout and multi-seed studies; accepts a change only if it improves out-of-sample results in most seeds |
| **AV Tax & Risk Officer** | Lot selection, short- vs long-term timing, drawdown and trade-count limits |
| **AV Portfolio Strategist** | Live phase: turns model output plus your real holdings into "no action / buy / sell / rotate" cards with reasons |
| **AV Narrative Analyst** | Live phase: logs timestamped AI opinions on news and sentiment so they can be scored after 6–12 months |

The backtester is always the judge; AI bots propose and explain, but never grade their own work.

---
## 8. v5 findings (run 2026-11-26; full tables in `results/v5/summary_v5.md`)

**Which signals flagged real tops and bottoms at the time** (`cycle_signal_event_study.csv`,
`cycle_signal_hits_detail.csv`). A hit means the signal fired within 120 days before to 30 days
after the hindsight extreme.

| Event (hindsight) | Signals that fired in time |
|---|---|
| Top 2017-12-16 ($19.6k) | MVRV-Z>7 (9 days before), MVRV>3.7 (9 days before), Mayer>2.4 (18 days before), Puell>4 (16 days before), Pi-Cycle (1 day after), halving window |
| Top 2021-04-13 ($63.4k) | Pi-Cycle (same day), MVRV-Z>7 (52 days before), MVRV>3.7, Mayer>2.4, F&G≥90, funding>50% (95–120 days before), halving window |
| Top 2021-11-08 ($67.5k) | **Only halving timing.** Every valuation signal stayed quiet. |
| Top 2025-10-06 ($124.8k) | **Only halving timing.** Every valuation signal stayed quiet. |
| Bottom 2018-12-15 ($3.2k) | MVRV<1, MVRV-Z<0, drawdown>75% (25 days before), F&G≤10, Puell<0.5, Mayer<0.8, halving window |
| Bottom 2020-03-12 ($5.0k) | MVRV<1, MVRV-Z<0, price<200-week MA, F&G≤10, funding<-10%, Puell<0.5 (all within 0–5 days) |
| Bottom 2022-11-09 ($15.8k) | MVRV<1, MVRV-Z<0, price<200-week MA, Puell, Mayer (120 days early), drawdown>75% (1 day after), funding |

Bottom signals fire early and often: Mayer<0.8 had 15 firing episodes, 8 of them false alarms.
Classic top signals worked in 2017 and April 2021 but **missed the last two tops**. Most of these
signals and thresholds were published between 2017 and 2020, so their 2013 and 2017 hits are
partly in the designers' own sample.

**Walk-forward, 2019-01-01 → 2026-11-26, $10k, mean of 3 seeds:**

| Strategy | After-tax CAGR | Max drawdown | Trades | Ending BTC-equivalent (after tax) |
|---|---|---|---|---|
| Buy & hold BTC | 37.2% | 76.7% | 1 | 2.01 |
| **v5 cycle-only (BTC↔cash)** | **41.2%** (37.2 / 42.1 / 44.2) | 70% | 1–7 | **2.55** |
| v5 cycle + alts (Coinbase incl. delisted) | 28.3% | 78% | ~218 | 1.24 |
| v5 cycle + alts (early Binance.US data) | 28.7% (15.5 / 19.4 / 51.2) | 82% | ~265 | 1.84 |
| v5 alts only, on BTC hold | 20.3% | 85% | ~197 | 0.72 |
| Fixed textbook rule (no fitting) | 31.2% | 81.6% | 6 | 1.41 |
| PERFECT HINDSIGHT (unattainable) | 89.2% | 54.2% | 9 | 25.5 |

**Static holdout (2024-01 → today):** cycle-only made **no trades**, so it matched buy-and-hold at
8.6%. The alt variants lost money (−3% to −40% CAGR). The fixed textbook rule also made no trades.

What this means in plain English:
* The cycle layer added value, but nearly all of it came from **one cycle**. It sold about a third
  of the BTC on 2021-01-09 at $40.6k (valuation signals were hot) and bought it back on 2022-06-20
  at $20.6k (bottom signals were hot). That one round trip is why it ends with more BTC. It did not
  sell near the Nov 2021 or Oct 2025 tops, because the signals didn't fire.
* The alt layer **did not work out-of-sample**. It traded too often and bought too many late,
  failing momentum coins. Holdout results were negative in every seed. It did catch some SOL moves:
  in the early-data variant it bought SOL on 2021-08-17 at $62 and sold on 2021-09-04 at $146
  (blow-off exit). It never bought SOL in 2020 at ~$1–3, and in one seed it bought near the Nov
  2021 top ($247) and stopped out at $168.
* The perfect-hindsight result ($10k → $56.8M from 2016, about 939 BTC-equivalent vs 17.5 for
  holding) shows how big the prize would be. No real-time rule here comes close.

---
## 9. Roadmap
1. **Cycle layer v6:** add top signals that adapt to shrinking cycle peaks, e.g. MVRV-Z or Mayer
   percentiles relative to the *previous* cycle peak rather than fixed 2017-era thresholds. Test
   long-term-holder spending proxies, and score each signal per cycle as genuinely out-of-sample.
2. **Alt layer v6:** far stricter entry (top-liquidity coins only, minimum market-cap proxy), fewer
   trades, sleeve capped by the BTC cycle phase. Use a cap-weighted leader basket instead of picking
   single coins.
3. **More early data** for alts (other free exchange APIs) and a decision on one paid whale or
   on-chain feed.
4. **Live daily runner** that reads your real holdings (CSV) and produces a "no action / buy / sell /
   rotate" card with reasons. Alerts only after you approve a channel.
5. **AI loop:** the AV Researcher proposes, the AV Auditor and AV Quant test, and the AV Narrative
   Analyst starts its forward-tested log now.

---
## v6 findings (draft, run 2026-11-26; full tables in `results/v6/v6.0/summary_v6.md`; params `results/v6/v6.0/model_v6.0.json`)
* **Built:** `src/cycle_v6.py` (signals), `src/strategy_v6.py` (cycle-only strategy), `src/run_v6.py` + `src/report_v6.py`
  (study), `tests/test_lookahead_v6.py` (truncation + scrambled-future on every new signal; passes). New top-signal
  families: MVRV-Z / Mayer / MVRV / Puell as a fraction of the previous confirmed cycle peak (an ATH counts only after a
  >= 50% drawdown confirms it), decaying thresholds, 4-year rolling percentiles, bearish divergence at all-time highs,
  and an LTH-spending proxy (30-day realized-cap growth; not a true LTH metric). Bottom score now needs 1-3 hot
  signals in agreement (searched).
* **Acceptance rule: FAIL.** Walk-forward 2019-01-01 -> 2026-11-26: v6 42.9% vs v5 41.2% after-tax CAGR (mean of 3
  seeds; v6 better in 2 of 3, drawdown 67.8% vs 69.9%). Holdout 2024-01-01 -> 2026-11-26: v6 beat v5 in 0 of 3 seeds
  (two ties with no trades, one loss: 4.3% vs 8.6%, though with a 32% vs 53% drawdown).
* The fitted v6 still made **no trades around the Oct 2025 top** and none near Nov 2021 except drift rebalances. Its
  walk-forward gain comes from selling more in Jan-Feb 2021. Its fitted Top score peaked at 0.17-0.38 in 2024-2025,
  below its ~0.5 sell tier, because the older v5 signals were quiet and diluted the new ones.
* Per-cycle scorecard: fraction-of-previous-peak MVRV (>= 0.7) and the divergence signals flagged all 4 main tops
  within 120 days, but often months early (2017-07 at $2.8k, 2025-04/05 at $93-107k), with 2-5 false-alarm episodes
  each. The decaying-threshold Mayer signal is broken: it fired almost continuously (gaps of 30 days or less) from Oct 2022 ($20k).
* Status: v5 cycle-only remains the reference model. Don't promote v6 yet.
