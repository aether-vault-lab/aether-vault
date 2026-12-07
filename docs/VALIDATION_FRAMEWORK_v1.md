# Validation framework v1 (A8): how we tune and test the model
Author: AV Auditor, 2026-12-06. Status: framework (rules for future preregistrations); it runs nothing and claims no result.
Context: the owner approved Tier A at 4:19 PM CT on 12/6 (PM transcript pos 871). His words describe tuning on all stored history and replaying the model's daily suggestions from the start. That replay is **in-sample** and would overstate performance. The PM and Coordinator adopted expanding-window walk-forward instead; this document makes that exact. History still counts as usable, under walk-forward discipline.

## 1. In plain words
- Tuning on all the history and then replaying the same history is like grading an exam with the answer key you studied from. The score is high because the weights memorised that past, not because they will work next month.
- Walk-forward fixes the biggest part of that. For each ~3-month block, we tune using only data from **before** the block, then run the block with those weights unchanged. The blocks are stitched into one daily replay with costs. That replay is the honest estimate; the all-data weights are for going forward only.
- It is still not enough. We have already seen how C2, C3 and the v0.3 holdout turned out, and we chose which ideas to try after seeing them. So walk-forward on that history is **necessary, not sufficient**: it is design-contaminated and optimistic. The clean test is the forward paper shadow (§4).

## 2. Primary method: expanding-window walk-forward (WF)
**W1 Blocks.** Block length L (default ~3 months, i.e. 13 weeks) and the start date are fixed in the prereg. Block b covers days [s_b, s_b+L). The first tuning window must be at least the prereg's minimum length (fixed, e.g. 2 years) so block 1 is not tuned on a scrap of data.
**W2 Tuning uses only timestamp < s_b.** The optimizer sees rows with timestamp < s_b − embargo (W4). Every feature is **point-in-time**: the value that was knowable at the decision time (available_at, not event time), never a back-filled or later-revised value (no restated vintages, no late dumps, no future-fitted scalers or percentile ranks). Parameters found for block b are applied unchanged for all of block b, including coin choices.
**W3 As-of universe.** For each block (and each day inside it) the tradable universe is the set of coins listed on Coinbase and not yet delisted on that date, built from Coinbase listing and delisting dates. A coin delisted later is still in the universe before its delisting (no survivorship), and its delisting is a real loss event when held. A coin not yet listed is not eligible, whatever its later data show. The universe file used is pinned by sha.
**W4 Embargo / purge.** Whenever a feature window or a label (the outcome the optimizer scores) spans the block boundary, drop tuning rows whose label window ends after s_b − e. Default **e = max(label horizon, longest forward-looking span, execution lag) + 1 day**, never less than the model's fill lag (v0.3: +2 days F lag). The prereg states the number.
**W5 Frozen before any run** (written into the prereg, hashed, FROZEN record, Auditor SIGNOFF): search space (parameters and their grids), objective, block length, start date, cost model (fees, spread/slippage, taxes treatment), tie-break rule, minimum first window, embargo e, peer-basket definition, and the cycle-phase definitions. **Changing any of them later is a new ledger trial** (§5) and a new prereg sha, not an edit.
**W6 Few parameters.** The search space is small and fixed. The Auditor refuses preregs where the grid has more configurations than the data can distinguish (rule of thumb: a grid larger than the number of independent episodes in the first window is a red flag, to be justified in the prereg).
**W7 Final weights.** After the WF is reported, the final live weights are tuned on **all** data once, by the same frozen procedure. They are used only going forward and are never evaluated on the history they were tuned on.

### What gets reported (all from 0444 files, with shas)
1. **Stitched OOS replay**: one daily series, with costs, against BTC buy-and-hold, cash (T-bill accrual) and a peer basket (the frozen, as-of basket). Active return and Sharpe versus each, max drawdown, turnover, cost drag, taxable events per year.
2. **In-sample-tuned replay**, labelled in its header and every table **IN-SAMPLE, NOT A PERFORMANCE ESTIMATE**, same costs and benchmarks, tuned on all the data and replayed from the start (this is what the owner's literal words describe).
3. **Why they differ** (stated in the report): the in-sample weights were chosen with knowledge of the whole path; the WF weights had to guess each next block. The gap is the optimism of tuning (search size × noise ÷ sample length) plus real regime change. A small gap with unstable weights is not good news; a large gap says the in-sample number is mostly fit.
4. **Stability**: (a) weight/parameter drift across blocks (table and plot of each tuned parameter per block, and the share of blocks that pick the same grid cell); (b) parameter-neighbourhood sensitivity: for each block, the OOS result at the chosen cell and at all adjacent cells (±1 step on each axis) as a grid; a spike surrounded by poor neighbours is a fit, not a finding; (c) results **by block** (every block, including the worst), and **by cycle phase** (bull, top, bear, bottom as defined in the prereg; phase labels may be assigned after the fact because they are for reporting, and must be flagged as such).
5. **Deflated Sharpe** (DSR) on the stitched OOS (§3).
6. **Caveat block**, verbatim: "The designers had already seen C2, C3 and the v0.3 results. Walk-forward OOS on that history is design-contaminated and optimistic. It can reject an idea; it cannot validate one."

## 3. How to count trials for the deflated Sharpe
The DSR bar is computed by the frozen statistics code, with N **read from the trial ledger** (`research/TRIAL_LEDGER.jsonl`, spec in `audits/A3-guard-spec-2026-12-06.md`), never typed in prose. For a walk-forward result the effective trial count has three parts; report all three numbers and the total.
- **N_ledger** = every variant registered or considered in the lineage up to and including this prereg (documented seed: 50 after v0.3, 53 after TD v1; both sourced in the A3 spec; any "N ≥ 56" statement is unsourced until itemised).
- **G** = tuning-grid configurations tried inside each block's optimizer. Count what the optimizer **actually evaluated** (grid points; for random or Bayesian search, every evaluation, taken from the optimizer log). The same frozen grid re-run in each block is **one search procedure**. Primary count (N_A): N_ledger + G, where G = the number of configurations in the frozen grid. Stress count (N_B): N_ledger + Σ over blocks of G_b. Report DSR at both. A claim of "survives deflation" needs N_A; the word "robust" needs N_B as well.
- **R** = re-specifications: every change to the search space, objective, block length, start date, cost model, tie-break, embargo, peer basket or any rule after a result was seen is a new `respec` ledger row that adds the **full** new grid size G' (not 1) and makes the earlier run a counted trial. Fixing a bug in signal mechanics that changes no rule does not count, but needs the BUG-FIX gate (§6).
Total for the DSR: N = N_ledger + G + R (N_A) or N_ledger + ΣG_b + R (N_B). T = number of daily OOS returns minus 1. The Sharpe is the stitched OOS **active** Sharpe after costs. No independence adjustment may be applied after the fact; any adjustment must be in the prereg.

## 4. Secondary method: forward paper shadow (clean by construction)
- From the **freeze date** of the frozen model, run it on live data as a paper book (no money, recommend-only), same costs and benchmarks (BTC, cash, peers). The frozen model's code and weights are hash-locked for the whole shadow; any change restarts the clock and is a new ledger trial.
- Report **weekly**: equity versus BTC, cash and peers, exposure, calls made, episodes open and completed.
- **Count episodes, not overlapping calls.** An episode is one completed decision cycle (a sell-down and its rebuy, or an entry and its exit) as defined in the prereg; overlapping daily calls inside one episode are one observation. Expect 1-3 tops or bottoms per cycle, so months for execution and selection ideas and 1-2+ years for cycle-timing ideas.
- **Pre-registered promotion rule** (numbers fixed in the prereg before the freeze; the Auditor's recommended floor is at least 5 completed episodes including at least one down-leg and one up-leg): (i) after the required episodes, active result versus BTC, cash and peers after costs positive in at least the prereg's fraction of episodes; (ii) drawdown no worse than the prereg bound; (iii) a sequential **stop** rule: stop and retire if the shadow trails BTC by more than the prereg margin after the minimum number of episodes. Nothing is promoted on weekly noise. Promotion needs an Auditor SIGNOFF on the shadow report.

## 5. Ledger rule
Every variant registered or considered, every grid, and every re-specification gets a ledger row before it is run (source, prereg sha, family, date). A looked-at-and-dropped variant counts. The conviction-tranche map (which signal level moves how much of the book) is part of the prereg and frozen with it.

## 6. Per-change gates
| Class | Examples | Gate before it ships |
|---|---|---|
| **LOW** | display, alert text, data-quality checks, logging; no signal logic | code review of the diff; unit tests pass; **byte-identical signal outputs** on a replay of existing logged days with and without the change (no new data fetched) |
| **BUG-FIX** to signal mechanics | a defect in fills, lags, state | synthetic proof the defect is gone (a test that failed before and passes after); **no edge claim**; label NEEDS-TEST; any change that alters real-data signals is then rescreened as below if it changes a rule |
| **NEW SIGNAL or SIZING** | new vote, threshold, tranche map | prereg with the conviction-tranche map frozen, ledger row(s), **walk-forward (§2) plus forward shadow (§4)**, Auditor SIGNOFF before the run |

## 7. Standing rules
1. **Real data only**; a number exists only if a script on this box produced it from downloaded data.
2. **Red flags need a source link**; without a primary-source link a flag is UNVERIFIED and cannot block or trigger anything.
3. **Every number must reproduce from a 0444 file** whose sha is in a manifest record (citation rule, A3 §3). Uncited or unpinned numbers are not evidence.
4. Never say **"optimized"**, "validated" or "proven" for any result of this framework; a walk-forward pass is "survived the screen". An in-sample result is never a performance estimate.
5. **Nothing ships from a descriptive or holdout-consumed result.** A result produced without an Auditor record carries `PROVISIONAL, NOT AUDITED` in its header.
6. A holdout is spent when scored; it cannot be re-used for another round, variant or plan.
7. No live alert or sizing change until the owner sees the results (his 12/6 approval).
8. The holdout salt is never read or written by any research code.

## 8. Order of work for the first walk-forward
Prereg draft → Quant writes the grid, objective, cost model, block rules → ledger rows written → FROZEN → code → CODE FROZEN → Auditor SIGNOFF (A3 gate) → one run → Auditor results review → report with the stitched OOS first, the IN-SAMPLE replay second and clearly labelled → forward shadow starts from the freeze date.
