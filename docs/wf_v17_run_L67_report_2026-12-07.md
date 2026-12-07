# v17 walk-forward on real history (run under OWNER_RUN_OK L67): results report

AV Quant, 2026-12-07 ~1:15 PM CT. Auditor review: `audits/wf-v17-run-L67-review-2026-12-07.md` (sha256 30722c94…), verdict **RESULTS REPRODUCED / ACCEPTED AS RECORDED; NOT A PASS stands; no MUSTs**. This report applies the Auditor's SHOULD items S-1 (flip-rate reading for (iv)) and S-2 (plan §10 labels). S-3 is future work and is not done here. No new run was made. No frozen code and nothing in `results/` was edited.

**Labels (plan §10, S-2):** **PROVISIONAL until reported** · **walk-forward OOS for parameters; NON-BLIND for design** · **2024-04-20→2026-11-28: CONSUMED holdout window** · **every historical output: event-time PIT; available_at is a download time before 2026-11-27 and real only from 2026-11-27; inputs are backfilled or revisable where marked** · **ETH and SOL: plain spot; staking yield not modelled; the owner's portfolio not in the test** · **survivor-selected universe** (ETH and SOL are large liquid coins today; SOL is a recent winner).

**Verdict: NOT A PASS.** Criteria (i), (ii) and (iii) each fail on their own. (iv) is **UNDECIDED** (see §5). The pass label "NOT REJECTED…" does not apply.

**All returns are PRE-TAX.** The v17 plan does not model US taxes, so there are no after-tax figures. "Vs BTC" means exp(active log wealth) − 1 against BTC buy-and-hold. **+60.5% vs BTC covers 2018-04-01→2026-11-28 only.** USD returns and max drawdowns in the tables are close-to-close over the same stitched test window only (the same span as summary.json `usd_ret` and `mdd`), not from 2015.

## 1. Held steps
| step | result | key numbers |
|---|---|---|
| (ac) load-only trace | PASS | 519 inputs, 520 opened; bad_code, bad_data and bad_modules all empty; inputs sha f54d7f0e… |
| D-3 recheck | PASS | EXACT match on cuts 2019, 2022, 2023, 2024, 2025; none refused |
| (f) E3 re-score | PASS | 4,150 days; primary lag 66 h; lag 65.5 h and empirical votes identical to primary; lag 1.95 h differs on 75 days |
| Excluded tickers (Delta 5) | UPI only | 0 member-days removed |

Run 12:44:03 → 12:54:19 CST, exit 0, one attempt. run.log warns three times about "UNRELATED PIN DRIFT" (D3_INPUT_REQUEST.md, src/monitor.py, src/universe_tiers.py). These are INFO only (Auditor memo §6).

## 2. Files and sha256
| file | sha256 |
|---|---|
| cs_build_notes/wf/v17_run_L67/run.log | f893807e282fa6dbc3e62fe8445ecd3b42a24114aed0fa76165ab8ff4fba0852 |
| cs_build_notes/wf/v17_run_L67/launch.py | d41553fc1b1e63674ceaac223dbf55245a90d3fe58472ebd4404be6cb6098ede |
| results/wf_v17_run_L67_20261207/SHA256SUMS | de8cfc030c317c5d8d74f5cc98c4a83d99f4ac5fa837c15535c4f60e25e7dcf2 |
| held_first_steps.json (D-3 is its `d3` block) | 4dcdae1e88217cf68c079d00102d4d6ada81477268e58703d379f08b9363409f (inner 4c933963…) |
| books.json | 26e4f44dec884dc0e5fcfde3a8682c63d454c78f78e06771685149813379df98 |
| streams.json | 397e968935655abf2557c3907131f7dd9ea9f2539ca1691fdbef471663035c54 |
| peers.json | 8f68434769b16ef27db0fcb4c5e05491a15afc9244040f77158522fa4cf57951 |
| stats.json | 7d0c6652c955e5417023f55a2934196f5c4edca2de63a988014b5bf1c849350d |
| labels.json | 35638a4bf874635f7a284ab96c63ae5fc54e1caf61788d4a7b6ae3530319af11 |
| interpretations.json | ae52431cd3554267a1a2d4a7443af484efaa586e74ca6e23448747bbd13403d5 |
| cs_build_notes/wf/v17_run_L67/analysis/summarize.py → summary.json | b259425e… → 862ad87b… |
| MANIFEST.jsonl (67 lines) / TRIAL_LEDGER.jsonl | 045f4e0a… / 030c4612… (both unchanged) |

## 3. Date ranges
The design has no separate holdout. Every test quarter is scored once, out of sample, and the design is NON-BLIND.
- Warm-up: 2015-07-20 → 2018-03-31 (default settings, cash start).
- Training for each test quarter: expanding, 2015-07-20 → the day before the quarter. J is scored on the 730-day tail (or the full window if shorter than 1,095 days).
- Stitched out-of-sample test: 35 calendar quarters, **2018-04-01 → 2026-11-28**, T = 3,163 daily returns. The last block starts 2026-10-01.
- CONSUMED holdout inside the test window: 2024-04-20 → 2026-11-28.

## 4. Results per λ and peers (test window 2018-04-01 → 2026-11-28, PRE-TAX)
Taxable events are counted as sell fills from 2018 on. The 2018 count may include some Jan–Mar warm-up sells, because the output's per-year counts have no sub-year split.

| stream | USD return | vs BTC | CAGR | max DD | fills | taxable sells (/yr) | active log wealth | active Sharpe |
|---|---|---|---|---|---|---|---|---|
| λ=0 primary, h tuned | +1607% | +96.2% | 38.8% | 65.8% | 75 | 40 (4.6) | 0.674 | 0.377 |
| λ=10 primary, h tuned | +1463% | +79.6% | 37.4% | 65.8% | 77 | 40 (4.6) | 0.586 | 0.330 |
| **λ=25 primary, h tuned (claim stream WF10-P3)** | **+1297%** | **+60.5%** | **35.6%** | **68.1%** | 65 | 31 (3.6) | **0.473** | **0.317** |
| λ=50 primary, h tuned | +1468% | +80.2% | 37.4% | 62.4% | 61 | 29 (3.3) | 0.589 | 0.368 |
| λ=25, fixed h=0 (no home bias), report-only | +501% | **−30.9%** | 23.0% | 59.5% | 59 | 28 (3.2) | −0.370 | −0.147 |
| λ=25 secondary arm, report-only | +1264% | +56.7% | 35.2% | 65.3% | 92 | 41 (4.7) | 0.449 | 0.268 |
| BTC buy-and-hold | +770% | 0 | 28.4% | 76.7% | — | — | 0 | — |
| Cash (T-bill) | +26.6% | −85.5% | 2.8% | 0% | — | — | −1.928 | −0.354 |
| B-LEDGER | −45.1% | −93.7% | −6.7% | 90.1% | not saved | not saved | −2.763 | −0.572 |
| ETH buy-and-hold (plain spot) | +335% | −50.0% | 18.5% | 89.8% | — | — | −0.693 | −0.172 |
| SOL buy-and-hold (from 2022-01-03, plain spot) | −58.6% | — | — | 94.3% | — | — | — | — |

Only λ=25 has a no-home-bias book. In the tuned streams h=1 was chosen in 31–32 of 35 quarters.

**Robustness books** (λ=25, same per-block settings, no re-tune; all report-only unless in a pass test):
| book | vs BTC | active log wealth | active Sharpe |
|---|---|---|---|
| (vii)(1) SOL excluded | +69.2% | 0.526 | 0.357 |
| (vii)(1) SOL excluded, 2022-01-03 → 2026-11-28 | +49.1% | 0.400 | 0.496 |
| (vii)(2) ETH excluded | +83.8% | 0.609 | 0.413 |
| (vii)(3) fees 1.0%/side | +51.4% | 0.415 | 0.278 |
| (vii)(5) BTC + USD only | +98.4% | 0.685 | 0.471 |
| (vi) start 100% BTC 2015-07-20 | +60.5% | 0.473 | 0.317 |
| (vi) start 100% BTC 2018-04-01 | +60.0% | 0.470 | 0.317 |
| (v) C4 added | +45.8% | 0.377 | 0.250 |
| S-3 V5T/V5B off | +48.5% | 0.396 | 0.251 |
| S-KZ Kraken zeros missing (report-only) | +60.5% | 0.473 | 0.317 (identical to primary) |
| E3 lag 1 h / 26 h / 38 h / 62 h | +54.8% / +60.3% / +45.7% / +59.3% | 0.437 / 0.472 / 0.377 / 0.466 | 0.295 / 0.317 / 0.247 / 0.312 |
| fill at t+1 close | +54.7% | 0.437 | 0.298 |
| cost 0.25%/side | +65.3% | 0.502 | 0.336 |

## 5. Pass criteria (claim stream WF10-P3-lam25-primary; N = 216, T = 3,163, sd_yr floor 0.235)
| criterion | value | verdict |
|---|---|---|
| (i) active Sharpe ≥ bar 1.2152 | 0.3166 | **FAIL** |
| (ii) DSR ≥ 0.95 | 0.1568 | **FAIL** |
| (iii) one-sided bootstrap p < 0.05 | 0.1914 | **FAIL** |
| (iv) active log wealth > 0 and selection not UNSTABLE | log wealth 0.4731 > 0; flip clause see below; live-option clause needs phase 2 (not run) | **UNDECIDED** |
| (v) C4-added keeps signs | 0.377 / 0.250 | pass |
| (vi) both start sensitivities positive | 0.473 / 0.317 and 0.470 / 0.317 | pass |
| (vii) five robustness books positive | all positive | pass |

**(iv) flip clause, restated per Auditor S-1.** The frozen `stats.flip_rates` returns the flip rate of the **combined top option (top subset and k_T together)**: 0.294 (frozen `top` = 0.2941). Plan §9 lists top subset and k_T as separate dimensions. On that reading, for the claim stream:
- top subset: 0.147
- k_T: 0.176
- bottom subset: 0.176
- k_B: 0.059
- h: 0.176

No separate dimension exceeds 0.25, so the flip clause **does not fire**. The highest separate dimension is 0.176, tied between k_T, bottom subset and h. (In frozen terms, the combined bottom option is also 0.176.) The live-option clause ("live all-data option chosen in ≥ 25% of the last 8 blocks") needs phase 2, which has not run. Therefore **(iv) is UNDECIDED**. It does not affect the verdict, which fails on (i), (ii) and (iii).

**Other streams, per-dimension flip rates.** Derived from the saved `choices` (35 blocks each) by counting changes between consecutive blocks:
| stream | combined top (frozen `top`) | top subset | k_T | bottom subset | k_B | h |
|---|---|---|---|---|---|---|
| λ=0 (P1) | 0.324 | 0.176 | 0.176 | 0.176 | 0.118 | 0.118 |
| λ=10 (P2) | 0.382 | 0.235 | 0.147 | 0.206 | 0.118 | 0.118 |
| λ=25 (P3) | 0.294 | 0.147 | 0.176 | 0.176 | 0.059 | 0.176 |
| λ=50 (P4) | 0.265 | 0.147 | 0.176 | 0.176 | 0.059 | 0.176 |

None of the separate dimensions exceeds 0.25 in any λ stream. The secondary arm (P5) saved no per-block choices, so it has no flip rates.

## 6. Which configuration changes the results support
**None as a claim.** Every gap between options is far below the statistical bar. Descriptively, λ=50 and the BTC + USD only book look better than the primary. Switching to either because of this run would be picking a winner after the fact. The consistent signal supports the tuned home bias the model already uses: the fixed h=0 book (−30.9% vs BTC) shows that the gain depends on the tuned h.

## 7. What we learned (NOT FOR SELECTION)
- **What helped:** the tuned BTC home bias (h=1 in 31 of 35 quarters on the claim stream), and a lower max drawdown than BTC (62–68% vs 76.7%).
- **What hurt:** holding ETH and/or SOL (excluding either or both improved results); adding C4; switching off V5; higher fees; the secondary alt arm (more trades, worse result).
- **Where it was wrong:** in the last 8 quarters of the claim stream the choice moved from Tb_k3/Ba_k2/h=1 (5 quarters) to Tb_k2/Bc_k2/h=0 (2 quarters), then to Tb_k2/Ba_k2/h=1. The combined top option is less steady quarter to quarter than its separate parts.
- **Meaning:** the edge over BTC (+60.5%, 2018-04-01 → 2026-11-28) has an active Sharpe of about 0.32. That is not distinguishable from luck at N = 216.

## 8. Taxable events per calendar year (sell fills; 2016 is warm-up; 2018 may include warm-up sells)
| stream | 2016 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | sells 2018+ (/yr over 8.66 y) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| λ=0 | 1 | 8 | 0 | 0 | 7 | 8 | 1 | 11 | 1 | 4 | 40 (4.6) |
| λ=10 | 1 | 8 | 0 | 0 | 7 | 8 | 1 | 11 | 1 | 4 | 40 (4.6) |
| λ=25 (claim) | 1 | 3 | 0 | 0 | 5 | 8 | 1 | 11 | 1 | 2 | 31 (3.6) |
| λ=50 | 1 | 3 | 0 | 0 | 3 | 8 | 1 | 11 | 1 | 2 | 29 (3.3) |
| h=0 fixed | 1 | 3 | 0 | 0 | 5 | 9 | 1 | 7 | 1 | 2 | 28 (3.2) |
| secondary | 1 | 3 | 0 | 0 | 6 | 8 | 9 | 9 | 1 | 5 | 41 (4.7) |

Orders per year on the claim stream (buys + sells): 2015: 4, 2016: 2, 2018: 3, 2019: 3, 2021: 9, 2022: 15, 2023: 4, 2024: 18, 2025: 1, 2026: 6.
