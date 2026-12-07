# v17 walk-forward run under L67: results review (AV Auditor, 2026-12-07)

Scope: the completed v17 walk-forward run of 12:44:03–12:54:19 PM CT under OWNER_RUN_OK L67. This was a lean review: static review plus spot-checks. I did not rerun the backtest, `runner.run`, the held steps or the walk-forward. My only real-data computation was a voter-level truncation check, run on a /tmp code copy with bytecode off. Nothing under `agents/*/secrets/` was opened. The only writes to the real repo are this memo and its sidecar. Scratch work is in `/tmp/av_l67` (`recompute.py` b1dd6a7b…, `trunc_check.py` c661e904…). Written about 1:05 PM CT.

## VERDICT: RESULTS REPRODUCED / ACCEPTED AS RECORDED. The NOT A PASS verdict stands.

Every headline number I could recompute matches the Quant's figure to full float precision, or within rounding. Criteria (i), (ii) and (iii) each fail on their own, so the claim stream does not pass whatever happens with (iv). There are no MUST items.

One correction is needed in the write-up (SHOULD, S-1 below). The Quant described (iv) as "unstable (top-subset flip 0.294 > 0.25)". That is not what the numbers show. The top subset by itself flips at 0.147. The 0.294 is the flip rate of the combined top option (subset and k_T together), which is the form the frozen `stats.flip_rates` computes. Plan §9 lists top subset and k_T as separate dimensions. On that reading no dimension goes above 0.25 (the maximum is 0.176), so the flip clause does not fire. The live-option clause of (iv) needs phase 2, which has not run. This does not change the verdict.

All results stay **PROVISIONAL** under plan §10 until they are reported with the required labels.

## 1. Integrity (all recomputed)
| item | claimed | on disk | ok |
|---|---|---|---|
| MANIFEST.jsonl (67 lines, 0444, mtime 12:42:09) | 045f4e0a… | 045f4e0ab2d93d7f28be375fe23070e476f6a2df07c60fd96a3e8e54852eb32d | yes |
| L1–66 prefix | 5909a3ff… | 5909a3ffbfb9dbea… | yes |
| L58 FROZEN / L65 CODE_FROZEN / L66 SIGNOFF / L67 OWNER_RUN_OK | e51b690c / 458e5691 / 4273b09a / a403650d | same; prev-line chain intact | yes |
| TRIAL_LEDGER.jsonl (59 lines, 0444, mtime 12/6 21:08) | 030c4612… | 030c4612e69f253dd85213a7b80ae66584d63ece4f1ee4b029082dabac2bfd1a | yes |
| plan (research/WALKFORWARD_FULLHISTORY_PREREG_DRAFT_2026-12-06.md and WF_DRAFT_6f347c91.md) | 6f347c91… | 6f347c91… | yes |
| code_frozen_file_shas_delta5.json | 359e1a07… | 359e1a07dd96… | yes |
| L65 bound files (213 `files` + wm_v15 by reference + Delta 5 changed/new + every pin + plan = 275 checks) | — | 275/275 match, 0 missing | yes |
| src/wf_v1, src/guards, src/wm_v15: any file modified after the 08:35 CF | — | none | yes |
| run.log | f893807e… | f893807e282fa6dbc3e62fe8445ecd3b42a24114aed0fa76165ab8ff4fba0852 | yes |
| launch.py | d41553fc… | d41553fc1b1e63674ceaac223dbf55245a90d3fe58472ebd4404be6cb6098ede | yes |
| SHA256SUMS | de8cfc03… | de8cfc030c317c5d8d74f5cc98c4a83d99f4ac5fa837c15535c4f60e25e7dcf2 | yes |
| held_first_steps.json | 4dcdae1e… | 4dcdae1e88217cf6… (inner sha 4c933963… also recomputes) | yes |
| books / streams / peers / stats / labels / interpretations | 26e4f44d / 397e9689 / 8f684347 / 7d0c6652 / 35638a4b / ae52431c | all equal; `sha256sum -c SHA256SUMS` OK on all 7 | yes |
| results files mode | 0444 | all 8 files 0444 | yes |
| analysis/summarize.py → summary.json | b259425e → 862ad87b | b259425e… → 862ad87b… | yes |
| 8:04 AM aborted artifacts (cs_build_notes/wf/v17_run/) | untouched | launch.py a2f5ccd3… (same as my Delta 5 memo); run.log 6a052340…, mtime 08:04:27; no results dir was ever created | yes (see U-7) |

INFO: six L65-bound files are mode 0644, though their hashes match. They are the packet, `tests/_guards_helpers.py` and `tests/test_guards_{citation,dsr,gate,ledger}.py`. None of them is on the run path.

## 2. Run order, owner OK and single attempt
* `launch.py` imports `wf_v1.runner` and calls only `runner.run("./results/wf_v17_run_L67_20261207")`. It passes no other arguments, so there are no `_gate/_require/_compute/_first/ctx` overrides and no parameters. It prints START, DONE or ABORT and nothing else.
* Order comes from the code. `run()` calls `run_gate`, then `require_procedure` ×5, then `preflight`, then `_owner_ok`, then `first_steps_real` ((ac), then D-3, then (f); any failure raises), then `compute_all`, then `write_outputs` (exclusive create, 0444). `held_first_steps.json` holds the ac, d3 and f blocks, and `write_outputs` cannot run unless all three completed.
* The run.log has only START, the three INFO warnings and DONE. It has no per-step markers (U-5).
* The owner OK used is not written to the outputs. I ran the frozen `_owner_ok` against the unchanged MANIFEST on a /tmp copy, and it returns line 67 (sha a403650d…). That is the only OWNER_RUN_OK after the L66 FREEZE signoff with CF sha 458e5691.
* There was a single attempt. Only one L67 run dir and one L67 results dir exist. A box-wide search found no other `wf_v17_run*` directory, and nothing else was written to src/ or results/wf* between 12:40 and 13:00. The only other files written then were the live monitor's outputs, which are unrelated. `write_outputs` uses `exist_ok=False`.
* The timestamps line up: L67 at 12:42:09, launch.py at 12:43, START at 12:44:03, outputs at 12:54:19.39–.44, DONE at 12:54:19, analysis at 12:55.

## 3. Claimed vs recomputed (my own code; no wf_v1/guards/wm_v15 imports except where noted)
| number | Quant | recomputed | how | match |
|---|---|---|---|---|
| T (OOS days) | 3163 | 3163 | len of own OOS slice of nav | yes |
| BTC benchmark path | — | max abs diff 0.0 vs peers.btc_bh | own build from raw pin cb_BTC.csv: 10000·close/open(2018-04-01) | yes |
| active Sharpe, claim stream λ=25 | 0.3166 | 0.31657178 | own a_t = Δlog nav − Δlog BH, ×√365 | yes |
| N | 216 | 216 | own ledger count: max(53,56)+109+51 | yes |
| trial sd_yr | 0.235 (floor) | raw 0.1445 → 0.235 | SD of the 21 saved option Sharpes | yes (inputs U-1) |
| bar | 1.2152 | 1.21519951 | own closed-form quadratic root (not the bisection in guards) | yes |
| DSR | 0.157 | 0.15683852 | own; skew 1.203, kurtosis 28.87 | yes |
| bootstrap p | 0.191 | 0.19138086 exact (frozen `wm_v15.stats.one_sided_p`, seed 20261206, on saved a_t); own independent stationary bootstrap 0.192 / 0.183 (two seeds) | | yes |
| top flip | 0.294 | 0.2941 combined top option; **top subset alone 0.147**; k_T 0.176; bottom subset 0.176; k_B 0.059; h 0.176 | from saved choices (35 blocks) | number yes, **label no (S-1)** |
| active log wealth | 0.4731 | 0.47305665 (> 0) | | yes |
| vs BTC | +60.5% | +60.49% | exp(Σa)−1, 2018-04-01→2026-11-28 | yes |
| h=0 book vs BTC | −30.9% | −30.93% (Sharpe −0.147) | | yes |
| (v) C4-added | pass | alw 0.377, Sharpe 0.250 | | yes |
| (vi) start BTC 2015 / 2018 | pass | 0.473 / 0.317 and 0.470 / 0.317 | | yes |
| (vii) SOL excl / ETH excl / fees 1% / λ=50 / BTC+USD | pass | 0.526/0.357, 0.609/0.413, 0.415/0.278, 0.589/0.368, 0.685/0.471 | | yes |

Mechanical criteria on the claim stream (`WF10-P3-lam25-primary`):
* (i) 0.3166 < 1.2152: **FAIL**.
* (ii) DSR 0.157 < 0.95: **FAIL**.
* (iii) p 0.191 ≥ 0.05: **FAIL**.
* (iv) active log wealth > 0. The flip clause depends on the reading (S-1). The live-option clause is not evaluated. Not decided, and immaterial.
* (v) pass. (vi) pass. (vii) pass.

The result is **NOT A PASS**. The pass label "NOT REJECTED…" must not be used.

## 4. Lookahead / survivorship / costs / start spot-checks
* **Voter truncation on real pinned inputs.** I used 5 decision dates: 2018-04-01, 2020-03-12, 2021-11-10, 2022-06-18 and 2024-03-14. For each date I removed every input row dated after it, cutting on both event time and `usable_at` where present. All 21 vote, regime and ratio arrays came out byte-identical on every day up to that date, and 19 of 21 arrays changed after it. A positive control (BTC close shifted one day ahead) was caught.
* **Selection.** `train_window` ends at b−1. In-sample replays and J stop at the close of b−1.
* **Fills.** An order decided at close t fills at the first real open in t+1..t+3 (INTERP-3). Orders decided at the last close are dropped.
* **Universe as-of.** All 85 delisted tickers with dates appear in the as-of daily members only inside [listing_date, delist_last_real_candle_date]. There were 0 violations in eligible_200, real_candle or listed_interval. Examples: ANT is eligible 2023-06-25→2024-01-05 (delist 01-05); BADGER 2022-05-01→2026-09-28; ACX 2025-03-08→2026-07-28.
* **UPI.** Its listing and delist dates are both UNKNOWN and it has 0 member-days, so excluding it is correct. Candle tickers are 477, which is 476 plus BTC.
* **Delist close-out.** It uses the pinned delist date (plan L63 rule). This is a plan-accepted use of a known delist date, not new lookahead.
* **Costs.** `Engine._fill` charges 0.5% per side on every fill, and both legs of a rotation. λ enters only J in selection (`walkforward.J`), not P&L, as the plan requires. Log wealth falls with fees as expected: going from 0.25% to 0.5% per side costs 0.0293, and from 0.5% to 1.0% costs 0.0585 (twice as much, as it should be).
* **Start.** nav has 4150 days, 2015-07-20→2026-11-28. nav[0] = 10000.0055, which is $10,000 cash plus one day of T-bill interest. The engine starts with cash 10000 and 0 units. The OOS series starts at the 2018-04-01 close, and its slice matches the saved oos_returns exactly.
* **Observations, not defects.** S-KZ (Kraken zeros treated as missing) is identical to the primary, so the zeros moved no decision. The 100% BTC 2015 start gives OOS returns identical to the cash start, because the two books converge before 2018-04-01. The e3 lag 1.95 h variant differs from the primary on 75 days, and that variant is report-only.

## 5. Labels and the non-frozen summary
* `labels.json` holds only the two Kraken labels, and `interpretations.json` holds INTERP-1..12 from frozen `engine.INTERPRETATIONS`. The frozen run writes **no** pass or fail label at all. The NOT A PASS verdict comes from the Quant's own reading of stats.json and the books, and it is mechanically correct for (i), (ii), (iii), (v), (vi) and (vii).
* `summarize.py` only reads the frozen outputs and writes `summary.json` in the cs_build_notes analysis folder. Its figures agree with mine: btc_ret, which is exp(active log wealth) − 1, alw, ash, flip rates, h counts, and the SOL-excluded figure over 2022-01-03+.
* Its "usd_ret" and "mdd" fields cover the OOS window only, not the period from 2015. A reader should be told that.
* It does not contain the verdict or (iv). Nothing in it misstates the frozen results.

## 6. Pin-drift INFO warnings
The warnings name `src/monitor.py`, `src/universe_tiers.py` and the missing `cs_build_notes/wf/v17_code/D3_INPUT_REQUEST.md`. They come from the guards' scoped pin check of older manifest records. No file in `src/wf_v1`, `src/guards` or `src/wm_v15` imports or opens any of them. The only mentions are a docstring in wm_v15/signals.py and a string list in wm_v15/gate.py, and gate.py was not imported. The (ac) trace shows bad_code, bad_modules and bad_data all empty, and wm15_imported = {wm_v15, wm_v15.constants, wm_v15.stats}. The warnings stay INFO, but the DE still owes the explanation.

## 7. Items
* **MUST:** none.
* **S-1 (SHOULD, report wording).** Restate (iv) as follows. "Flip clause: the frozen code's combined top option flips at 0.294 (> 0.25). Under plan §9's separate dimensions (top subset 0.147, k_T 0.176, bottom subset 0.176, k_B 0.059, h 0.176) none exceeds 0.25. Live-option clause not evaluated (phase 2 not run). (iv) is undecided and does not affect the verdict, which fails on (i), (ii) and (iii)." Do not write "top-subset flip 0.294".
* **S-2 (SHOULD, report).** The report must carry the plan §10 labels:
  * PROVISIONAL until reported;
  * NON-BLIND for design;
  * CONSUMED holdout window 2024-04-20→2026-11-28;
  * event-time PIT;
  * ETH/SOL plain spot;
  * survivor-selected universe.
  
  Say that +60.5% is relative to BTC over 2018-04-01→2026-11-28 only. Say that the h = 0 book (−30.9% vs BTC) shows the gain depends on the tuned h.
* **S-3 (SHOULD, future hardening, no code change now).** Have run.log write per-step markers and the owner-OK line sha. Add a unit test that pins the flip-rate definition to the plan text.

## 8. What I could not verify
* **U-1.** I did not replay the 21 option Sharpes behind sd_yr. Their raw SD is 0.144, below the 0.235 floor. Any error there could only matter if the true SD were above 0.235, and that would raise the bar and still fail.
* **U-2.** I did not replay the stream and book NAV paths themselves. Doing so is the backtest. I checked them only for internal consistency: the OOS slice, the benchmark from raw candles, cost scaling and start state.
* **U-3.** The outputs do not save weights or fills. I therefore could not compare per-date rebalance weights with inputs, and used the real-data voter truncation check instead.
* **U-4.** I accepted the (ac) inputs sha f54d7f0e (519 inputs), the D-3 EXACT match on 2019/2022/2023/2024/2025 and the (f) re-score from held_first_steps.json, whose inner sha I verified. I did not recompute them.
* **U-5.** Step order rests on the code structure and the output structure. The run.log has no step markers.
* **U-6.** The owner OK used was inferred as L67 by running `_owner_ok` on the unchanged MANIFEST. The run record does not contain it.
* **U-7.** No earlier memo pinned the 8:04 run.log sha (6a052340…). Only its unchanged mtime (08:04:27) and the matching launch.py sha support "untouched".
* **U-8.** I reviewed the secondary arm, B-LEDGER, the delist close-out and peers statically only. Phase 2 (the live all-data tune) has not run, so the live-option clause of (iv) is not evaluated.
* **U-9.** I did not rerun the wf_v1 unittest suites in this review. They passed at CF, as covered in the Delta 5 memo.
