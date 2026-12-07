# Aether Vault redesign plan for the owner (plain English)

AV Coordinator, Mon 2026-12-07 (US Central time, CT). **PLAN ONLY.** Nothing was run, tuned or fetched to write this. Nothing trades or goes live, and **UPSIDE_ORDERS stays 0**. Every number comes from the section files in this folder or the v17 results files. Estimates are labelled as estimates, and unchecked items are labelled **unverified** or **snippet-only**.

**Files read (sha256 prefix checked; all match the prefixes given):** QUANT 4c32afb0 · AUDITOR 3fdabca4 · NARRATIVE 0627e54c · RESEARCHER 1210fdda · DATA 3f5f87e8 · STRATEGIST eabf0ca1 (no prefix was given, so this one is computed) · BRIEF b895351c · [v17 report](../wf_v17_run_L67_report_2026-12-07.md) 544029ec · Auditor's v17 review 30722c94.

## 0. Bottom line

Build on v17 and the earlier models. The target is one blended ensemble of the v5 cycle model, v17, the E3 overlay and new factors, where each new factor sits at **zero weight until it earns a place**. Each of your ideas is a candidate, and none is thrown out. Here is where the evidence pushes back:

1. **A constant flow of top-mover trades has lost in every test so far.** On the 2019–2026 walk-forward, v5 cycle-only made 41.2% a year after tax in 1–7 trades, and cycle plus alts made 28.3% in about 218 trades ([DESIGN.md](../../DESIGN.md)). In v17, holding ETH or SOL hurt. Published research on cross-coin momentum is weak once costs count.
2. **The ~1,300% is not evidence yet.** It is +1,297% before tax. BTC alone made +770% in the same window, so the edge is +60.5% vs BTC. It failed all three luck tests and vanishes without the BTC home bias.
3. **The luck bar is much higher than v17 used.** About 47,000 rule variants have been tried across all versions, not the 216 v17 counted. The score a new design must clear rises from 1.215 to **1.553** (full history) and **1.697** (last 5.5 years). v17 scored 0.317.
4. **History can only reject ideas.** We have seen every day since 2015, so a real verdict comes only from paper trading forward from a locked date (Auditor). For a small edge that takes years.

So the plan is to log the new data forward, blend with pre-written equal weights, and paper-track v17 exactly as it ran.

## (a) A plan for each of your four points

### a1. Top-mover rotation across the full Coinbase list (Quant §1; Auditor §4)
- **Universe:** every Coinbase USD market that existed on each date: **478 non-stable USD markets, 86 of them delisted** (52 real delistings and 34 renames such as MATIC→POL, so a rename isn't scored as a death). Stable and wrapped coins are excluded.
- **Candidate "R1":** each week, rank coins by past return (skipping the last 7 days). Buy only from the top 3 or 6 that also beat BTC, and keep one until it drops below rank 2k. Move the sleeve to cash when BTC sits below its 200-day average two weeks running. A coin must have $5M median daily volume to enter. "Top movers" use trailing data only. Read after the fact, "pick only the top moves" is perfect hindsight, which DESIGN.md calls unattainable. The test grid has 24 cells (look-back 28/56/112 days, 3 or 6 names, trade band or none, BTC core 0% or 40%).
- **Costs (Quant estimates, not measured):** about 6% of the portfolio a year in fees and slippage at ~25 rotations a year, and about 25 taxable sells a year (range 15–40) against 3.6 in v17. A blended version would show about 8–15.
- **Research against:** no cross-coin momentum in 2014–2018 ([Grobys & Sapkota](https://doi.org/10.1016/j.econlet.2019.03.028)), "almost non-existent" with realistic costs ([Han, Kang & Ryu](https://doi.org/10.1093/rapstu/raag011)), and daily reversal in small coins ([Zaremba et al.](https://doi.org/10.1016/j.irfa.2021.101908)). **For:** a composite of many trend signals on liquid coins ([Fieberg et al.](https://doi.org/10.1017/s0022109024000747)) and an equal-weight trend ensemble on the top 20 coins ([Zarattini et al., working paper, not peer reviewed](https://doi.org/10.2139/ssrn.5209907)). Both are very recent. The Researcher read abstract pages, not full papers.
- **On your card (Strategist §1):** a **top-mover watch list**, while the day's call stays "NO ACTION" until signals are strong. A call must pass three guards: BTC is the default destination, only one named destination, and a finished peer/BTC/cash dive. A rotation fires once per episode, which stops the daily repeat selling that drained BTC in the old C3 model.

### a2. Research-based starting mix and weights (Researcher §3–4; Quant §5)
- **Method:** group indicators into families, weight equally within a family, use three coarse tiers across families, and size by inverse volatility. Fitted "optimal" weights usually lose to simple ones out of sample ([Timmermann](https://doi.org/10.1016/s1574-0706(05)01004-9), [DeMiguel et al.](https://doi.org/10.1093/rfs/hhm075)), and published effects shrink after publication (58% on average in equities, [McLean & Pontiff](https://doi.org/10.1111/jofi.12365)).
- **Researcher's starting tiers (judgement, not fitted):** trend/regime ~30%; cross-sectional composite ~20%; on-chain valuation (BTC only) 10–15%; leverage/funding risk gate 10–15%; macro ~10%; sentiment ≤5%; **whales, mirroring, influencer calls and news 0% until earned.**
- **Quant's ensemble:** equal weights across admitted members (v5 cycle, E3, R1, and v17 only if it earns its place after costs), with no member above 50%. Most members are BTC price rules, so the real number of independent bets is small.
- **Every candidate's admission test (Quant §5.3):** better with it than without it after costs, in at least 2 of 3 sub-periods, still positive at 1.0% fees per side, no worse drawdown, and a factor t-statistic of at least 3 ([Harvey, Liu & Zhu](https://doi.org/10.1093/rfs/hhv059)) where one exists. Passing earns **paper tracking, never a claim**.

### a3. Cowen / Into the Cryptoverse and InvestAnswers as confirmation (Narrative §2–4)
- **Verdict (Narrative and Auditor): confirm, never tune.** We found no independent track record for either. Cowen's own memo grades his calls, and InvestAnswers' win rates are self-reported and in-sample. Both overlap what v5 already uses, so agreement isn't independent evidence.
- **We can rebuild** the bull-market support band and log-regression bands from our own candles, using an expanding as-of fit ([explainer](https://deepbluealpha.io/research/ben-cowen-logarithmic-regression-bands-explained)). **We can't rebuild** Cowen's 0–1 risk metric ([site](https://intothecryptoverse.com), closed formula) or InvestAnswers' IADSS ([page](https://www.investanswers.io/product/iadss), paid and closed). For those we log only what they publicly say.
- **Point-in-time stamping (Narrative §4; Auditor §3):**
  - Each call keeps the platform's publish time and our own first-seen time. `usable_at` is the later of the two plus delay, and a signal fills at the next daily open at the earliest.
  - Sources: YouTube [RSS](https://www.youtube.com/feeds/videos.xml?channel_id=UCRvqjQPSeaWn-uEx-w0XOIg) (newest 15 videos only), X posts keyed on numeric id (Cowen is now @benjamincowen, id 943506806931734528, after an April 2026 handle change; InvestAnswers is id 37084745), and dated [memos](https://benjamincowen.com/reports). Transcripts are hashed when first seen.
  - Extraction is literal (asset, direction, level), with **no LLM scoring of historical text**. The account list is frozen first and includes a control set.
  - Backfilled calls can only reject. Scorable calls are rare, so reaching the 56-call minimum takes months.
- **Selection bias:** these two were picked because they're well known now, and that can never count as evidence (Auditor §3).

### a4. Real data for whale flows, account mirroring and influencer calls (Data §2–3; Narrative §5)
On-chain transfers are immutable, but the labels ("exchange", "smart money") are assigned later from later performance. Back-applied labels are hindsight, so these sources are **forward-only**.

| Source | What it gives | Cost (vendor pages, 12/7) | Verdict |
|---|---|---|---|
| Held: Coin Metrics Community (restated), Binance Vision, Kraken liquidations, ETF flows; [Etherscan free tier](https://etherscan.io/apis) | Exchange flows, open interest, raw wallet balances | Free | **Adopt** as proxies |
| [Whale Alert Alerts API](https://developer.whale-alert.io/documentation/) | Live large-transfer alerts, no history. Starts a true point-in-time clock | **$29.95/month**, 7-day trial | **Forward trial, needs your OK** |
| [CryptoQuant Professional](https://cryptoquant.com/pricing) | Exchange netflow, on-chain API | $99–109/month | Only if the free flows test shows signal |
| [Hyperliquid public API](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint) and leaderboard file | Positions and fills for a fixed wallet watch list. The leaderboard is a current ranking with no history | Free | **Forward trial**, list chosen by a rule written first; candidate only after 2 forward quarters. Leaderboard file undocumented, not fetched |
| [Nansen](https://docs.nansen.ai/getting-started/credits), Arkham, Glassnode, Santiment, Dune, Tardis, [CoinGlass](https://docs.coinglass.com/reference/plans-and-permissions) | Labels, whale metrics, liquidations | About $49 to $584+/month; several prices unverified | **Skip**: hindsight labels, or cost outweighs value |
| Cowen and InvestAnswers calls | RSS, X tools, PDFs | Free | Forward log only |
| Delisted-coin prices | Already served free by the Coinbase API | Free | **Adopt** |

The Researcher found **no peer-reviewed evidence** for on-chain account mirroring. The only verified "smart money" paper ([Baur & Smales](https://doi.org/10.1002/fut.22332)) uses CFTC futures data. Mirroring also suffers from survivor leaderboards, copy delay and wallet profit that can't be copied (Data §3).

### a5. Testing without overfitting (Quant §2; Auditor §1, §8–9)
- **Trial count (Quant Rev 3, c7d3730c, with the Auditor's N rulings applied):** base N = **47,300** (v17's 216 plus the v4–v6.3 family, whole-market arms, cs_v03 and the Researcher's candidates, each sourced in QUANT §2.2). R1 brings it to 47,355 and the ensemble to **47,365**. The bar stays 1.553. N never goes down, and every reuse, weighting scheme, account list and loop rerun adds rows.
- **Bars (Quant §2.2):** deflated-Sharpe **1.553** over the full 8.7 years and **1.697** over 5.5 years, versus v17's 0.317. R1 would need to be about five times better than v17.
- **Rules:** one hashed, Auditor-reviewed plan frozen before data is seen; a small fixed grid; a 28-day purge between train and test; 15-split cross-validation; 5 seeds; stability checks (coin exclusion, year, liquidity, delisting haircut 0/−50/−90%, 1% fees, start dates); ensemble weights fixed in advance, with a test that scrambled outcomes leave them unchanged. The Auditor requires 13 lookahead tests with positive controls, such as a truncation test at 200 dates, a dead-coin injection test and a no-LLM-in-replay check.
- **History is reject-only (Auditor M6).** The 2024-04-20 → 2026-11-28 window is consumed, and delisted-coin history was already used in v17's side checks and earlier models. The verdict comes only from **forward paper trading after a freeze**, with a kill rule.
- **How slow that is (Quant §3.1):** at v17's active Sharpe of 0.3166, t = 2 takes about **40 years**. One pre-registered candidate must beat 1.65 after 1 year, 1.17 after 2, 0.95 after 3, 0.74 after 5 and 0.52 after 10 (up to 5 candidates tracked: 1.93 / 1.45 / 1.23 / 1.02 / 0.80). Forward tracking mostly catches **failure**.

## (b) Honoring point 4: penalty-25 + home bias

**Real v17 numbers** (walk-forward 2018-04-01 → 2026-11-28, 35 quarters, **pre-tax**, [v17 report](../wf_v17_run_L67_report_2026-12-07.md)):

| | Claim stream (λ=25, tuned bias) | BTC buy-and-hold | No bias (λ=25, h=0) |
|---|---|---|---|
| USD return | **+1,297%** | +770% | +501% |
| vs BTC | **+60.5%** | 0 | **−30.9%** |
| Per year / max drawdown | 35.6% / 68.1% | 28.4% / 76.7% | 23.0% / 59.5% |
| Taxable sells | 31 (3.6 a year) | n/a | 28 |

Also in the report: cash +26.6%, ETH plain spot +335%, SOL from 2022-01-03 −58.6%, and the old B-LEDGER benchmark −45.1%. Home bias was chosen in 31 of 35 quarters. Dropping ETH (+83.8% vs BTC), SOL (+69.2%) or both (BTC + USD only, +98.4%) also scored better than the claim stream.

**It failed all three luck tests:** active Sharpe 0.3166 vs a bar of 1.2152 (N = 216); deflated Sharpe 0.157 vs 0.95 needed; bootstrap p = 0.191 vs 0.05 needed. The Auditor reproduced the numbers: **NOT A PASS**. Labels that must travel with it: PROVISIONAL, NON-BLIND design, consumed holdout 2024-04-20 → 2026-11-28, pre-tax, survivor-selected universe (SOL is a recent winner), plain-spot ETH/SOL with no staking, and "+60.5% covers 2018-04-01 → 2026-11-28 only." The report supports no tuning as a claim, because λ=50 and BTC-only looked better only after the fact.

**Plan (Quant §3; Auditor §5 supports it):**
1. **Forward paper-track v17 exactly as run**, labelled **"CANDIDATE: FAILED LUCK TESTS, NOT A CLAIM"**, with refit dates fixed in advance (next 2027-01-01 UTC) and no "typical choice" picked after the fact. Quant's proposed kill rule: drop it if after at least 2 years the cumulative gain vs BTC is below about −0.24 (−0.30 at 3 years).
2. **Carry one coarse idea into the next version:** a BTC core of 0% or 40% as a single cell in R1's grid. The test may reject it, because your 12/6 4:40 PM decision made the BTC core optional. The tuned settings (λ, h, subsets, k) are not copied.
3. Reusing the setting is a **new trial** (Auditor M5). Never quote "1,297%" without "+770% BTC / +60.5% vs BTC / failed luck tests."

## (c) Quick wins: display-only, recommend-only
Nothing turns on until you review it, and UPSIDE_ORDERS stays 0. Anything shown as a signal carries "NO STATISTICAL CLAIM" and goes through the Strategist → Auditor gate (Auditor §6). Strategist's ten, lowest effort first: (1) a summary line when all coins are REPEAT; (2) the card-display switch in the 7:15 AM asset blocks; (3) the trim CANCEL line on the hourly card; (4) sell-side CANCEL lines in Tax & Risk; (5) a "TODAY'S CALL: NO ACTION" header; (6) a count of recommended trades against the ~20–30 a year aim; (7) a stale-data guard that marks calls built on stale inputs not actionable; (8) the rotation-call block, paper first; (9) an "Ensemble view" block showing each component's vote, with the blended score printed as NOT COMPUTED until weights are frozen; (10) a paper row for v17 labelled as a failed candidate. Narrative adds free items: a forward log of Cowen/InvestAnswers calls, first-seen archives for exchange status, hacks and SEC feeds, a daily support-band and log-regression display row, and a black-swan banner that pauses new buy suggestions without changing weights.

## (d) Rough usage cost and timeline
- **Compute (Quant estimate, from v17's 616-second run):** about 24 minutes to 12 hours of CPU, central ~2 hours, for the full R1 + ensemble test. A dry run on synthetic data replaces the guess.
- **Tokens:** not measured and not in the repo. PM can read usage with its tools. The plan limits chatter to one pre-registration, one Auditor review plus at most one follow-up, one run, one results review and about 8–10 bot messages in Phases 1–3. Each added signal family costs another gate cycle.
- **Data spend:** free-first. The only paid item recommended is the optional Whale Alert trial at **$29.95/month**. Any purchase needs your explicit approval (Auditor §6).
- **Timeline (Quant §4.3, §6.7; all conditional on your OK and the gates):**

| When (CT) | What |
|---|---|
| by Wed 12/9 | You choose scope |
| Mon 12/14–Thu 12/17 | Pre-registration written, Auditor review, frozen |
| **Mon 12/21** | First run (R1 + ensemble, reject-only), **only after your explicit OK** |
| Wed 12/23 | Auditor results review and plain-English report |
| Mon 2027-01-04 | First quarterly loop run and v17 forward refit |
| 2027-05-29 / ~2027-06-21 | E3's existing first forward evaluation / first 6-month review of the new paper books |

About 1.5 weeks to a first reject-only verdict after the go-ahead, if there are no data gaps. The v17 shadow's first row could come **Wed 12/9 at the earliest**, only if your OK and the logger gates all land on 12/8 (Data Engineer's estimate; no agent has agreed to it).

## (e) The self-improvement loop (Quant §6; Auditor §7)
**In one sentence:** the system keeps watching and recording, re-checks its settings once a quarter inside ranges agreed in advance, and changes nothing else without a new written plan, the Auditor's review and your OK.

| How often | What happens | May it change anything? |
|---|---|---|
| Daily | Data refresh, paper rows for every tracked model | No |
| Weekly (Sunday close) | R1 and ensemble paper decisions, scorecard vs BTC and cash, trade and tax-event counts | No |
| Monthly | Health check: data gaps, delistings, slippage vs assumed, forward results vs the kill rule | Can only **pause** a model |
| Quarterly | Refit inside the pre-set grid on frozen code | Yes, **paper only** |
| Yearly | Full re-evaluation: leave-one-out, admission re-tests, cost check | Proposes only |

- **May change on its own, within pre-agreed ranges:** look-back (28/56/112 days), names held (3 or 6), trade band, BTC core (0% or 40%).
- **Needs the full gate (new plan, Auditor, your OK):** adding or removing any factor, data source or model; universe rules; cost assumptions; ensemble weights; pass bars, kill rules and trial counting; holdout dates; lookahead tests; any move from paper to recommend or live.
- **Every rerun is a logged trial,** even one that changes nothing. A failed rerun is never repeated with tweaks, and the loop never grades itself.
- **Pauses it:** a feed more than 3 days stale, a failed gate, costs 1.5× the assumption for two months, a forward result below the kill rule, a model trading over 2× plan, or a changed code hash.
- **Next run:** first R1 + ensemble test **Mon 12/21** (if you OK it); first quarterly run **Mon 2027-01-04**.

## (f) Decisions needed from the owner (yes / no)
1. **Start the v17 paper-only forward shadow** per DATA.md Part A? It makes no trades or Coinbase calls, sends no alerts and changes no sizing. It needs a new logger, a frozen line and Auditor sign-off first, and its first row is the day after your OK and those gates.
2. **Approve scope for the next version:** write the pre-registration for the blended ensemble (R1 capped sleeve, v5 cycle, E3, v17 as a candidate), with a reject-only history test? This is the Quant's recommended scope. It only writes the plan, and the run needs a separate OK.
3. **Judge the redesign tests pre-tax**, as v17 did and as your 12/6 standing rule says? The Quant drafted after-tax tests. Yes keeps pre-tax, and no switches to after-tax.
4. **Allow position caps in the plan** (Quant's draft: 25% of the portfolio per coin, rotation sleeve at most 30%, no blend member over 50%), despite your 12/6 rule of "no hard caps, size by conviction tranches"?
5. **Give one standing OK for the quarterly paper refit** (bounded, paper only)? If no, each run needs its own OK.
6. **Start free forward logging of Cowen and InvestAnswers calls** (timestamps and hashed text only, no scoring, no effect on the model)?
7. **Start the free forward Hyperliquid leaderboard snapshot and a small wallet watch list** (data only, weight 0)?
8. **Pay $29.95/month for the Whale Alert Alerts API** as a forward trial, stopped after one quarter if it adds nothing? Nothing is signed up for without your yes.
9. **Approve free data tidy-ups:** decode the 84 delisting dates offline, archive the daily Coinbase products pull, and run one-off CoinMarketCap (keyless) and Wayback cross-checks?
10. **Let the team build the display-only card items (c1–c7) for your review** before any appears on your live card?

Not asked now: CryptoQuant Professional ($99–109/month; only if the free flows test shows signal) and the other paid sources in a4 (recommended skip).

## Where the sections disagree, and open items
- **Delisted count:** DESIGN.md says 98 and the v17 plan says 86. The Data Engineer's check (Part B) says **86 is right** for the 478-market universe, and the 98 also counts 12 stable or wrapped products. That meets the Auditor's reconciliation demand (M4). DESIGN.md L36 has been corrected to say this (Coordinator, 13:37 CT).
- **How much N moves the bar:** AUDITOR §2 and NARRATIVE §7 repeat "216 → 400 trials adds only ~0.045". That holds only for small N. The Auditor's ruling that all earlier searches count supports the Quant's corrected figures (bar 1.215 → 1.553). QUANT Rev 3 applies the Auditor's N rulings (base 47,300). The Auditor is still reviewing the loop section.
- **Delisted history "unused in v17":** the Quant's first draft said so and the Auditor said it was wrong. The corrected QUANT shows it was used in the D-3 check, the secondary alt arm and B-LEDGER, but not in the main BTC/ETH/SOL book. **The Auditor's version stands.**
- **λ=25 + home bias as a "prior":** the Researcher says use it as a prior centre. Quant and Auditor say track it as frozen and carry only the coarse BTC-core cell, because tuned values import selection bias. **The Auditor says it supports the Quant's version**, which this plan follows.
- **Weights and members:** the Researcher's tier percentages differ from the Quant's equal weights. The Auditor requires weights fixed in advance and not fitted. It allows equal weights or a frozen written rule and hasn't chosen. I carry equal weights as primary and the tiers as one pre-registered alternative (an extra trial). The Researcher treats v17 as the base, while the Quant admits it only if it earns its place. The Researcher's leverage gate (H-026) appears in QUANT only as a generic "new factor." Whether the Quant's 200-day filter revives the failed TD trend idea is **unruled**, and it counts in N either way.
- **Your standing rules vs the drafts:** the Quant's after-tax tests and caps conflict with your 12/6 rules (CHANGELOG L404, L644: ignore taxes, no hard caps). Those are decisions 3 and 4. **Correction to an earlier summary:** v17 is **pre-tax**, with no after-tax figures. An earlier message to you said taxes were applied.
- **Unverified or snippet-only:** Narrative marks 14 sources snippet-only (for example the [support-band history page](https://deepbluealpha.io/research/bull-market-support-band-history), a podcast-aggregator listing of Cowen's 12/7 dominance video, and the NSA, CNBC and AP items) and opened 43. The Researcher read abstracts only. Several vendor prices are unverified (DATA §5), and Whale Alert's higher tiers are search-only. Cowen's and InvestAnswers' track records have **no independent audit**.
