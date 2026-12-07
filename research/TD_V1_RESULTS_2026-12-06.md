# TREND_DERISK v1.0: screen (a) results, 2026-12-06 — **FAIL**

Plan: `research/TREND_DERISK_PREREG_v1.0_FROZEN_2026-12-06.md` (sha `60660349…2eca`, mode 0444), frozen before any TD code.
Records (own hash chain, `prereg-registry/TD_MANIFEST.jsonl`; the shared `MANIFEST.jsonl` is read-only and was not touched):
L1 `TD FROZEN` → L2 `TD CODE FROZEN` (9/9 synthetic tests, `tests/logs/td_v1/test_td_v1.log`) → L3 `TD RUN PHASE1` (the one run).
Outputs: `results/td_v1/phase1/` (`results.json`, `episode_log.json`, `paths_C2.csv`, `paths_C3.csv`, `SHA256SUMS` sha `8f53b199…8043`).
Labels: **NON-BLIND** (both windows were seen before the plan was written), pre-tax, recommend-only. Data sealed at 2024-04-19;
the v0.3 holdout (2024-04-20 → 2026-11-28) was not loaded. No independent Auditor reviewed this run (plan §D); the decision is the
mechanical output of the frozen rule.

## Outcome
**FAIL: no variant passes screen (a). Per the plan the TD idea stops here: no forward paper test is started and nothing is wired.**
All three variants beat buy-and-hold on point estimates in both cycles, but none comes close to significance, none clears the
N = 53 deflated-Sharpe bar, and none scores HIT on the 2021-11-08 top. "Positive but not distinguishable from luck on 1–2 episodes
per cycle" is the honest reading.

### C2 2016-07-18 → 2020-05-10 (DSR bar N=53: 1.3838/yr)

| Book | End $ per $1 | CAGR | Max DD | Sharpe | Sortino | Mean BTC exposure | Days E<1 | Fills/yr | End BTC per 1 BTC | Active log vs BH | Active Sharpe (90% CI) | Boot p (1-sided) | Mean daily active, 95% CI (bp) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TD-1 | 20.79 | 121.6% | 65.2% | 1.48 | 2.23 | 0.72 | 730 | 1.57 | 1.608 | +0.475 | 0.39 (-0.57, 1.13) | 0.234 | -4.7 to +13.8 |
| TD-2 | 21.28 | 123.0% | 65.2% | 1.47 | 2.21 | 0.72 | 504 | 2.10 | 1.647 | +0.499 | 0.40 (-0.51, 1.15) | 0.221 | -4.7 to +14.0 |
| TD-3 | 28.06 | 139.7% | 65.2% | 1.56 | 2.36 | 0.76 | 435 | 1.84 | 2.171 | +0.775 | 0.65 (-0.19, 1.34) | 0.120 | -2.1 to +15.5 |
| BH | 12.92 | 95.6% | 83.8% | 1.24 | 1.83 | 1.00 | 0 | 0.00 | 1.000 | — | — | — | — |
| CASH | 1.06 | 1.4% | 0.0% | n/m | n/m | 0.00 | 1393 | 0.00 | 0.082 | -2.505 | -0.80 (-1.76, 0.10) | 0.922 | -42.8 to +6.4 |
| E0-BTC | 6.77 | 65.1% | 80.5% | 1.05 | 1.55 | 0.88 | 481 | 1.31 | 0.524 | -0.646 | -1.11 (-2.02, -0.16) | 0.961 | -9.9 to +0.0 |
| P-BTC | 5.98 | 59.8% | 82.6% | 1.02 | 1.49 | 0.85 | 616 | 1.05 | 0.463 | -0.770 | -0.96 (-1.99, -0.09) | 0.964 | -11.5 to +0.3 |
| P-ALT | 7.28 | 68.3% | 89.8% | 1.05 | 1.52 | 1.00 (crypto) | 0 | 2.62 | 0.563 | -0.574 | -1.07 (-2.01, -0.10) | 0.945 | -9.3 to +0.3 |

### C3 2020-05-11 → 2024-04-19 (DSR bar N=53: 1.3699/yr)

| Book | End $ per $1 | CAGR | Max DD | Sharpe | Sortino | Mean BTC exposure | Days E<1 | Fills/yr | End BTC per 1 BTC | Active log vs BH | Active Sharpe (90% CI) | Boot p (1-sided) | Mean daily active, 95% CI (bp) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TD-1 | 8.98 | 74.5% | 70.1% | 1.32 | 2.03 | 0.76 | 365 | 1.01 | 1.205 | +0.187 | 0.14 (-0.66, 0.95) | 0.376 | -7.4 to +9.8 |
| TD-2 | 9.64 | 77.7% | 58.8% | 1.41 | 2.21 | 0.68 | 539 | 3.55 | 1.294 | +0.258 | 0.18 (-0.73, 0.99) | 0.359 | -8.1 to +12.1 |
| TD-3 | 12.80 | 90.9% | 55.6% | 1.54 | 2.43 | 0.71 | 477 | 3.30 | 1.719 | +0.542 | 0.40 (-0.43, 1.13) | 0.202 | -5.1 to +13.4 |
| BH | 7.45 | 66.4% | 76.7% | 1.12 | 1.67 | 1.00 | 0 | 0.00 | 1.000 | — | — | — | — |
| CASH | 1.09 | 2.2% | 0.0% | n/m | n/m | 0.00 | 1440 | 0.00 | 0.147 | -1.920 | -0.77 (-1.78, 0.19) | 0.901 | -33.5 to +6.4 |
| E0-BTC | 3.80 | 40.3% | 76.7% | 0.89 | 1.30 | 0.89 | 519 | 1.01 | 0.510 | -0.673 | -1.27 (-2.30, -0.18) | 0.948 | -10.5 to +0.0 |
| P-BTC | 2.96 | 31.7% | 76.7% | 0.80 | 1.17 | 0.80 | 519 | 1.78 | 0.398 | -0.922 | -0.79 (-1.92, 0.13) | 0.909 | -16.2 to +2.5 |
| P-ALT | 4.62 | 47.4% | 81.4% | 0.92 | 1.33 | 1.00 (crypto) | 0 | 88.78 | 0.620 | -0.477 | -0.98 (-1.74, -0.20) | 0.975 | -6.6 to -0.1 |

### Screen (a) checks

| Variant | C2 active>0 | C2 Sharpe>bar | C2 Holm | C3 active>0 | C3 Sharpe>bar | C3 Holm | C3 2021-11-08 top HIT | PASS |
|---|---|---|---|---|---|---|---|---|
| TD-1 | yes | no | no | yes | no | no | no | **FAIL** |
| TD-2 | yes | no | no | yes | no | no | no | **FAIL** |
| TD-3 | yes | no | no | yes | no | no | no | **FAIL** |

Sells per calendar year (taxable BTC→cash events): C2 TD-1: {'2016': 1, '2018': 3}; C2 TD-2: {'2016': 1, '2018': 3}; C2 TD-3: {'2016': 1, '2018': 3}; C3 TD-1: {'2021': 3}; C3 TD-2: {'2021': 5, '2022': 4}; C3 TD-3: {'2021': 5, '2022': 4}

Notes: Sharpe/Sortino are on daily simple returns, rf = 0, √365. CASH Sharpe is not meaningful (near-zero variance) and is shown as
n/m. P-ALT is a BTC↔coin sleeve book (always fully in crypto). Baselines E0-BTC, P-BTC, P-ALT were recomputed with the frozen v0.3
code and reproduce `results/cs_v03/phase1/perf.csv` exactly (e.g. C3 P-BTC 2.962, E0-BTC 3.801, P-ALT 4.621). Bootstrap: stationary,
mean block 30 d, 10,000 draws, seed 20261129.

## Why it failed (what we learned; NOT FOR SELECTION)
- **Late at tops.** The 20-week-SMA cross comes weeks after the peak. 2017-12-16 top: first sell decided 2018-02-04 at $8,168
  (top close $19,650). 2021-11-08 top: TD-2/TD-3 first sell decided 2021-12-05 at $49,484, sells averaged $45,993, below the
  scorer's 80%-of-top bound ($54,044). MISS at every top in both windows.
- **Whipsaw in a mid-cycle drawdown.** C3 TD-2 sold May–Jul 2021 (avg $36,950), then the trend re-entry bought back Aug 24 2021 at
  $49,505 (−25% on that round trip). A second round trip Dec 2021 → Apr 2022 lost 1.3%. Only the 2022 → Jan 2023 trip paid (+58%).
- **Worst single trade: TD-1 in C2.** A 2016-08-28 cross below (ATH within 365 d) sold 1/3 at $573; with no trend re-entry the
  backstop bought back 2017-08-30 at $4,599 (−87.5% per BTC sold). TD-2/TD-3 re-entered that one in 2 weeks at $607 (−5.5%).
- **The edge is in the bear-market exits, which are few.** C2 2018 exit (TD-3 back in 2019-02 at $3,428 via the 365-day backstop,
  +125% per BTC sold) and C3 2022 exit carry almost all of the active return. Two to three episodes cannot be significant.
- **TD-3 (trend + backstop) was best in both cycles** because the backstop re-entered earlier than the trend rule in both bears
  (2019-02-06 vs 2019-04-02; 2022-12-07 at $17,089 vs 2023-01-24 at $22,921). This is a post-hoc observation, not a finding.
- **Drawdown help is real but modest:** C3 max drawdown 55.6% (TD-3) vs 76.7% (BH); C2 65.2% vs 83.8%.
- **Taxable events are low:** 0–5 sells per calendar year, far under the ~20/yr soft target.
- **The screen is close to impassable by design.** At N = 53 the bar is ~1.37–1.38 active Sharpe over 4 years; per the plan's own
  power table a true active Sharpe of 1.0 needs ~2.7 years for 50% power on a *clean* sample. A FAIL here does not prove the idea is
  worthless; it proves the backtest cannot support it.

## Next ideas (ranked; each would need a NEW pre-registration with the cumulative count carried, N ≥ 56)
1. If the owner still wants it watched: register a **report-only shadow** of TD-3 on forward data (no gate, no alert, labelled
   "failed screen (a)"). That is selection after seeing these results and must be counted as such.
2. A faster top-side trigger (e.g. weekly close below the 10-week SMA *after* a ≥ X% drawdown from ATH) — only testable on future
   cycles, since C2/C3 are now used three times over.
3. Drop the R1/R2 trend re-entry (it whipsawed in 2021) and test backstop-only re-entry paired with a bottom signal, on forward data.
