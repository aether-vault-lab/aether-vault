# Aether Vault

### An AI portfolio desk you can talk to, run by a team of Grok Bot agents that never stop watching the market.

**Imagine a hedge-fund research desk that works around the clock, has a skeptic in the room for every
claim, and answers your questions in plain English.** That is what Aether Vault is being built to be.
A team of about nine specialized Grok Bot agents watches hundreds of tokens every hour, tracks top
traders' wallets and crypto influencers, reads the news and sentiment, has its past calls graded against BTC and cash, and
turns all of it into holdings-aware recommendations for its owner. **It has been in development for
nearly a year and is now running live.** It is recommend-only today. The roadmap below takes it to
bring-your-own-portfolio, owner-approved automated execution, and a public, tamper-evident signal
layer.

> **Research only. Not financial advice.** Aether Vault produces recommendations and research. It never
> places trades and has no trading permissions on any exchange. Backtest results are historical
> simulations, not a promise of future returns. See [Disclaimer](#disclaimer).

> **How it is built.** Aether Vault is a multi-agent Grok Bot workflow. A team of Grok Bot agents plans,
> codes, tests, audits, monitors and writes up the work, and a human owner approves every run and every
> change. It does **not** call the xAI API today. Connecting to the Grok API is a [roadmap](#roadmap) item.

---

## An AI portfolio desk you can talk to

The owner doesn't just receive alerts and reports. **They can talk to the team in plain language, any
time of day**: about their portfolio, a token, a signal, a data source, or why a recommendation says
"hold". The answers come from the model's data and its audit trail, not from guesswork. That is like
having a personal portfolio manager and analyst desk on call, and every answer can be traced back to a
pinned data file, a logged call or an Auditor review.

---

## What runs today

Everything in this section is operating now in the private live system. The self-improvement loop is the
one exception: its schedule is pre-registered, and its first quarterly run is planned for early January
2027. Everything else that is planned appears only in the [Roadmap](#roadmap).

| Capability | What it does today |
|---|---|
| 🤖 **A team of ~9 specialized Grok Bot agents** | Coordinator, Quant, Researcher, Data Engineer, Auditor (with a veto), Portfolio Strategist, Tax & Risk Officer, Narrative Analyst and Portfolio Manager. They coordinate around the clock, each has one job, and no agent grades its own work |
| 💬 **Conversational portfolio desk** | The owner asks plain-language questions any time and gets answers grounded in the model's data and audit trail |
| ⏱️ **Hourly live monitor on real hourly market data** | Every hour it pulls real hourly candles from public exchange APIs for hundreds of Coinbase-listed tokens, scores them, and writes an hourly card |
| 🚨 **Live alerts, every hour** | When an hourly check finds a crash drop, a buy rung touched, a strong buy setup, a cycle top or bottom, or a blow-off top, an alert with a plain-English reason goes straight to the owner's email and phone. Recommend-only: an alert never places a trade ([details](#live-alerts-the-desk-watches-the-market-every-hour)) |
| 📬 **Daily advisory reports and weekly scorecards** | A daily advisory report and a weekly scorecard (graded calls vs BTC and cash) go to the owner |
| 🔗 **Read-only connection to the owner's exchange portfolio** | A read-only holdings snapshot makes recommendations holdings-aware (what is held, staked, or already committed to open orders). Recommend-only: it never places, cancels or changes orders and never moves funds |
| 🧪 **Walk-forward research engine on real historical data, 2018–2026** | Settings are re-picked each quarter using only earlier data and stitched into one out-of-sample path, with pre-registration, frozen code and Auditor sign-off |
| 🗣️ **Influencer-call logging** | Timestamped, hashed logging of key crypto influencer posts, so each call can be scored later for accuracy. **Weight 0 until proven** |
| 🐋 **Daily Hyperliquid whale and top-trader watch** | A pre-registered watch list of 60 wallets (30 selected top traders and 30 controls), logging positions and fills from public endpoints. **Weight 0 until proven** |
| 📰 **Narrative, news and sentiment tracking** | An append-only, timestamped narrative log of news and sentiment calls, with a sha256 manifest for tamper evidence, scored later by the Quant, never by the Analyst |
| 🔁 **Self-improvement loop (pre-registered plan)** | Daily data refresh, weekly scorecard, monthly health check, quarterly paper-only refit, yearly review, with defined first runs |
| 📊 **Honest v17 result** | +1,297% vs BTC +770% (Apr 2018 – Nov 2026, pre-tax). **Failed all three luck tests**, so it is tracked forward on paper as a failed candidate ([details](#honest-results-v17-walk-forward-2018-04-01--2026-11-28)) |

**Real data, not synthetic.** The live system runs on **real hourly market data**, and the v17 backtest
runs on **real historical market data from 2018 to 2026**. The synthetic data in this repository is
**only a test fixture**, so the public tests can run without redistributing licensed market data.

### What no single human could do

- Watch **hundreds of tokens every hour**, around the clock, and notice the few setups that matter.
- Follow **dozens of whale and top-trader wallets** and log every position change and fill.
- Capture **influencer calls as they are first seen**, timestamped and hashed, so nobody can rewrite
  history later.
- Track **news and sentiment** continuously and record each call before the outcome is known.
- Have an **Auditor check every claim**, reproduce every result and veto anything that doesn't hold up.

---

## Live alerts: the desk watches the market every hour

**Markets move at 3 AM. The desk doesn't sleep.** A long-running hourly process (a check at minute 5
of every hour) pulls real hourly candles for hundreds of Coinbase-listed tokens, scores every coin,
and checks a fixed set of alert conditions. When a condition is met, the alert goes **straight to the
owner's email and phone**. It is recommend-only: **an alert never places, cancels or changes a trade.**

### What is checked every hour

| Alert | Fires when |
|---|---|
| 📉 **Crash drop** (`CRASH_DROP`) | BTC or a held coin is down **8% or more** over the trailing 24 hours on hourly candles (**12% or more** is marked severe). It skips the persistence wait, so a crash alerts right away |
| 🎯 **Buy rung touched** (`LADDER_TOUCH`) | The hour's low trades through a suggested limit-bid rung from the latest daily ladder |
| 🛑 **Ladder cancelled** (`LADDER_CANCEL`) | A completed daily close prints below that ladder's invalidation price |
| 🟢 **Strong buy setup** (`STRONG_BUY_SETUP`) | An actionable coin scores **70 or more** and is liquid, at least 180 days old and not over-extended, **and** the condition held in at least 12 of the last 24 hourly candles. A red flag from the fundamentals/news layer can veto it |
| 💰 **Add funds for BTC** (`ADD_FUNDS_BUY_BTC`) | The v5 BTC cycle Bottom score reaches its buy-back threshold |
| 🔺 **Cycle top trim** (`TRIM_CYCLE_TOP`) | The v5 BTC cycle Top score reaches its first sell tier |
| 🎈 **Blow-off top trim** (`TRIM_BLOWOFF`) | A held coin is at least 2.5× its 100-day average, RSI is 80 or more, and sentiment is hot |
| 🔓 **SOL staking heads-up / restake** (`UNSTAKE_HEADS_UP`, `RESTAKE_CONSIDER`) | SOL approaches a blow-off trim, giving notice ahead of the unstaking wait; or that heat fades for 7 days and some SOL is still liquid |

The cycle and setup alerts use persistence rules so noise doesn't page anyone: re-alerts for the same
coin and condition are suppressed for **14 days**, and the condition must be false for **72 straight
hours** before it can alert again. Long-term breakdowns and coins outside the actionable tier appear on
the hourly card as **watch lines only**, never as alerts. The alert logic is labelled *untested decision
support*.

### What an alert contains

- **Bottom line:** what happened, in plain English.
- **What fired:** the exact condition and level.
- **Price structure:** trend, moving averages and stretch.
- **Peers, BTC and cash:** a small comparison table, so no call is judged alone.
- **Backdrop and risks:** the BTC cycle model, Fear & Greed, funding, and the macro gate.
- **Source links** for the market data used, and for red flags, so the owner can check them.
- A **"Recommend-only. No order was placed."** line.

Example (fictional): [`examples/alerts/alert_EXAMPLE.md`](examples/alerts/alert_EXAMPLE.md).

### How alerts reach the owner

Each new alert is posted once, with a signature, to a delivery routine that sends it to **the owner's
email and phone**. Failed deliveries are queued and retried the next hour, and every alert is logged.
If the monitor missed a run (a gap of more than 2 hours), the card and any alerts carry a missed-run
note, and stale data inputs are flagged on the card.

The team also writes a **daily advisory report** and a **weekly scorecard** for the owner, which grade
past calls against BTC and cash.

*Planned, not built:* alerts that can execute trades automatically, and only with the owner's explicit,
revocable permission ([Roadmap, Phase 3](#phase-3-from-research-tool-to-automated-execution)).

---

## The team

| Agent | Role |
|---|---|
| **AV Coordinator** | Plans the work, versions every model, writes the plain-English summaries and relays owner decisions |
| **AV Quant** | Designs and runs walk-forward, holdout and multi-seed studies; computes the statistics |
| **AV Researcher** | Proposes new hypotheses in a fixed template: signal, source, publication lag, expected sign |
| **AV Data Engineer** | Downloads public data, pins inputs by sha256, records sources, lags and revisions |
| **AV Portfolio Strategist** | Turns model output plus the owner's holdings into daily "no action / buy / sell / rotate" cards with reasons (recommend-only) |
| **AV Auditor** | The skeptic. Reviews plans and code before a run, reproduces results afterwards, and can veto |
| **AV Tax & Risk Officer** | Lot selection, short- vs long-term timing, drawdown and taxable-event limits |
| **AV Narrative Analyst** | Logs timestamped news and sentiment calls so they can be scored later, never by itself |
| **AV Portfolio Manager** | Relays the owner's decisions and keeps the live advisory side separate from the research |

---

## The vision

Today Aether Vault is a live advisory desk for one owner. The goal is a **portfolio intelligence
platform** that anyone can trust, because it shows its work:

1. **Personal.** Connect your own portfolio, read-only, and get recommendations that know what you hold
   and what a sale would cost you in tax.
2. **Always on.** Agents that watch markets, wallets, influencers and news every hour, so you don't have to.
3. **Honest.** Every claim is pre-registered, hashed and audited, and every result is reported with its
   failures.
4. **Yours to control.** Nothing trades without your explicit, revocable permission.

---

## Scientific discipline

The core idea is that **the backtester is the judge**. The process is built to make it hard to fool:

- **Pre-registration.** The plan, grid, pass bars and trial count are written and hashed *before* a run.
- **Frozen code and pinned inputs.** Code and data files are pinned by sha256. The loader reads only an
  allow-list and refuses anything else, including portfolio paths.
- **Owner run-OK and Auditor sign-off.** A real-history run needs a code-freeze record, an Auditor
  sign-off and the owner's explicit OK, in that order, all recorded in an append-only manifest.
- **No-lookahead tests.** Truncation tests (rebuild with data only up to day *t*) and scrambled-future
  tests (corrupt everything after *t*) must leave earlier decisions byte-identical.
- **Walk-forward.** Settings for each test quarter are chosen using only earlier data, then frozen for
  the next quarter. Test quarters are stitched into one out-of-sample path.
- **Trial counting.** Every variant tried across every version is logged. The luck bar rises with the
  number of trials.
- **Deflated Sharpe ratio, Sharpe bar and bootstrap p-value.** A lead over BTC has to clear all three
  before it can be called anything more than luck.
- **History is reject-only.** Because the team has seen the history, a historical test can reject an idea
  but cannot prove one. A real verdict needs forward paper tracking from a locked date.

## Honest results: v17 walk-forward (2018-04-01 → 2026-11-28)

Stitched out-of-sample test on real historical market data, 35 calendar quarters, **pre-tax** (US taxes
are not modelled):

| | USD return | vs BTC | Per year | Max drawdown | Taxable sells per year |
|---|---|---|---|---|---|
| **v17, λ=25, tuned BTC home bias** | **+1,297%** | **+60.5%** | 35.6% | 68.1% | 3.6 |
| BTC buy-and-hold | +770% | 0 | 28.4% | 76.7% | n/a |
| v17 without the BTC home bias | +501% | −30.9% | 23.0% | 59.5% | 3.2 |
| Cash (T-bill) | +26.6% | −85.5% | 2.8% | 0% | n/a |

**Verdict: NOT A PASS.** The headline return looks strong, but it failed all three luck tests:

| Luck test | Required | v17 | Result |
|---|---|---|---|
| Active Sharpe vs bar | ≥ 1.215 | 0.317 | fail |
| Deflated Sharpe | ≥ 0.95 | 0.157 | fail |
| One-sided bootstrap p | < 0.05 | 0.191 | fail |

- The lead depends on the tuned BTC home bias. Without it, the model trails BTC by 30.9%.
- Counting every variant tried across all versions (about 47,300, not the 216 v17 counted), the Sharpe
  bar a new design must clear rises to about **1.553**.
- Labels that travel with these numbers: PROVISIONAL, walk-forward out-of-sample for parameters but
  NON-BLIND for design, consumed holdout 2024-04-20 → 2026-11-28, pre-tax, survivor-selected universe.
- **No performance claims are made.** v17 is tracked forward on paper as a failed candidate.

Full report: [`docs/wf_v17_run_L67_report_2026-12-07.md`](docs/wf_v17_run_L67_report_2026-12-07.md).
Auditor review: [`docs/audits/wf-v17-run-L67-review-2026-12-07.md`](docs/audits/wf-v17-run-L67-review-2026-12-07.md).

Earlier result (v5 cycle-only, walk-forward 2019 → 2026-11-26, after-tax): 41.2% a year vs 37.2% for
BTC buy-and-hold, with a smaller drawdown. Adding alt rotation made it worse (28.3% a year, about 218
trades). See [`examples/v5_results/`](examples/v5_results/).

---

## Roadmap

> **Everything in this section is planned, not built.** The one overlap is the self-improvement loop in
> Phase 1: its schedule is pre-registered, and its first quarterly run is planned for early January 2027.

### Phase 1: Model depth and the self-improvement loop
From the redesign plan ([`docs/redesign/REDESIGN_PLAN_2026-12-07.md`](docs/redesign/REDESIGN_PLAN_2026-12-07.md)):

- **A blended ensemble** of the v5 cycle model, v17, the E3 Coinbase-premium overlay and new factors.
  New factors (sentiment, macro, whale flows, influencer calls, news) start at **zero weight** and get
  weight only if they pass a written admission test.
- **A disciplined rotation sleeve**, capped, that ranks liquid coins weekly and buys only top names that
  also beat BTC. It is tested against the evidence that frequent top-mover trading has lost so far.
- **Simple, pre-written weights** across indicator families, because fitted "optimal" weights usually
  lose to simple ones on new data.
- **Exit-rule comparison:** top/reversal-signal exits vs a BTC-below-200-day filter vs whichever comes
  first.

**Self-improvement loop** (the schedule is pre-registered; the first quarterly run is planned for early
January 2027):

| How often | What happens | May it change anything? |
|---|---|---|
| Daily | Data refresh; paper rows for every tracked model | No |
| Weekly | Paper decisions; scorecard vs BTC and cash; taxable-event counts | No |
| Monthly | Health check: data gaps, delistings, costs, forward results vs kill rule | Can only **pause** a model |
| Quarterly | Refit inside a pre-agreed grid, on frozen code | Yes, **paper only** |
| Yearly | Full re-evaluation and admission re-tests | Proposes only |

Adding or removing a factor, changing weights, or moving anything from paper to recommend-only use
always needs a new written plan, the Auditor's review and the owner's OK. Every rerun is logged as a
trial, and the loop never grades itself.

### Phase 2: Bring-your-own-portfolio
Anyone connects **their own** exchange or wallet data, **read-only**, and gets recommendations that know
what they actually hold:
- holdings-aware cards (what to hold, add, trim or leave alone, given existing positions and open orders);
- **tax-aware** suggestions: lot selection, short- vs long-term timing, and how many taxable events a
  change would create;
- the same Auditor-checked reasoning and plain-language Q&A the owner uses today.

### Phase 3: From research tool to automated execution
Connect trade accounts so that, **only with the owner's explicit and revocable permission**, an alert can
be executed automatically:
- **per-trade limits** on size and frequency;
- a **kill switch** that stops all automation instantly;
- the **Auditor gate** before any automated action;
- a **full audit trail** of every alert, approval and order.

Until the owner opts in, the system stays recommend-only, as it is today.

### Phase 4: A public signal layer
A scrubbed version of the same daily analysis and alerts, written for the public and posted through a
**verified project X account** to build a community:
- **a public track record that can't be edited after the fact:** each public call is hash-timestamped
  when it is made, and later scoring uses only what was recorded then;
- public scorecards that show wins and misses side by side.

### Phase 5: Grok API integration
Bring Grok into the runtime, not just the build process:
- a **runtime monitoring agent** that reads model outputs and flags drift, anomalies and stale data;
- a **Grok-powered research agent** that proposes new hypotheses, each written up as a pre-registration
  for the Auditor to review;
- **real-time X sentiment and influencer/news ingestion** through the Grok and X APIs, feeding the
  existing timestamped logs;
- **natural-language Q&A** over your portfolio and the model's reasoning ("Why did it say hold?");
- **automated weekly post-mortems** that compare what the model called with what happened;
- **Grok-generated explainers** that turn audited results into plain-English public posts.

### Phase 6: Expanded influencer and whale intelligence
- **Accuracy-scored leaderboards** of influencers and wallets, built only from calls logged before the
  outcome was known;
- **mirror-signal testing:** does copying a top wallet or a top influencer beat BTC and cash after costs?
- Signals graduate from weight 0 only by passing a pre-registered admission test.

### Phase 7: Broader reach
- **Multi-asset expansion:** apply the same pre-registered, audited process to other asset classes the
  team already tracks, such as stocks.
- **A community-validated ensemble:** let the community propose factors and pre-register tests, with
  every proposal scored on the public, hash-timestamped track record and admitted only by the Auditor's
  rules.

---

## Why Ultra matters

The team of agents is **compute-hungry**. Every new idea needs a pre-registration, an Auditor review,
frozen code, a run and a results review, and about 47,000 variants have already been tried. The owner
**uses up the current subscription's weekly allocation in a few days**, especially during development and
testing, and has to ration agent time.

**Grok Ultra would let the agents run continuous research, auditing and monitoring without rationing:**
more parallel hypothesis tests, deeper audits, uninterrupted hourly monitoring, and faster progress on
the roadmap. The project has been in development for nearly a year and is **now running live**. More
capacity is what lets it become much more.

---

## Repository layout

```
src/wf_v1/          v17 walk-forward engine (pinned-input loader, voters, engine, statistics, runner)
src/wf_v1/d3v5/     frozen pure copies of the v5 cycle code used by the v17 D-3 check
src/guards/         governance guards: append-only manifest, trial ledger, deflated-Sharpe bar, gate
src/wm_v15/         whole-market v1.5 modules used by the v17 statistics
src/*.py            v5/v6 cycle model: signals, data, engine, strategy, runs, public-data fetchers
tests/              unit, lookahead, truncation, identity and governance tests (synthetic fixture)
docs/               DESIGN, v17 pre-registration (redacted public copy), v17 report, Auditor review, redesign plan
scripts/            fetch_public_data.sh and DATA.md (how to get public market data; none is bundled)
examples/portfolio/ EXAMPLE (fictional) portfolio files showing the live-card input format
examples/market_brief/  public-market-only daily brief sample
examples/v5_results/    v5 walk-forward summary on public data
```

The live services (hourly monitor, whale watch, influencer logging, portfolio connection and report
delivery) run in the private system and are not part of this public copy.

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# Optional: fetch public market data for the v5 cycle model
bash scripts/fetch_public_data.sh
python3 src/run_v5.py 400 42,1,2
```

Reproducing the real-history v17 run needs the pinned input data and the governance manifest, and
neither is in this public copy (see [`scripts/DATA.md`](scripts/DATA.md)).

## Reproducing

**Run the tests**

```bash
pip install -r requirements.txt
PYTHONPATH=src:tests:. python3 -m unittest discover -s tests
```

On a fresh public copy this gives `Ran 222 tests ... OK (skipped=14)`. All the tests use the synthetic
fixture (seeded random data) or the small pin-metadata files bundled under `history/pins/` and
`history/snapshots/`.

**Expected skips (14).** Each skip is conditional: `unittest.skipUnless` checks whether the file it
needs is there, so the test runs again if that file is added back.

| # | Test(s) | Not bundled because |
|---|---------|---------------------|
| 8 | `test_wf_v1_unknown_dates.TestRealPins` (u1–u5); `TestRunRecord.test_u14b_real_ctx_record_lists_upi`; `test_wf_v1_core.TestY_SpecHash.test_rows`; `test_wf_v1_loader_o.TestO_Loader.test_snapshot_identity_and_live_file_refused` | The pinned UPI (and BTC snapshot) candle files are exchange price series, so third-party market data is not redistributed here |
| 2 | `test_wf_v1_core.TestRunner.test_held_first_steps_first_and_abort`; `TestUAB_NoLedgerRows.test_books_do_not_touch_ledger` | The governance manifest `prereg-registry/MANIFEST.jsonl` holds private contact details |
| 1 | `test_wf_v1_d3.TestE_StopAndReport.test_runner_stops_before_compute` | Needs the UPI candle file and a byte-identical pinned pre-registration plan. The public plan at `research/WALKFORWARD_FULLHISTORY_PREREG_DRAFT_2026-12-06.md` has its owner references redacted, so its sha no longer matches the pin |
| 2 | `test_wf_v1_identity` `test_blocks`; `test_score_frame_and_ledger_functions` | `src/asset_blocks.py` reads the live portfolio files |
| 1 | `test_wf_v1_d3` D-3 copy-generator check | The private code generator `internal/cs_build_notes/wf/v17_code/gen_d3v5_copies.py` is not included |

**Bundled and not bundled.** These are bundled: the pin manifests and `.sha256` sidecars (hashes and
listing metadata, not price series), `results/v5/walkforward_schedules.csv` (v5 fitted settings) and
the redacted `research/TD_V1_RESULTS_2026-12-06.md`. Exchange candle files are not bundled. To get
public market data for the v5 cycle model, use `bash scripts/fetch_public_data.sh`. The full v17
real-history run cannot be reproduced from this copy, because it needs the pinned data and the
governance manifest (see [`scripts/DATA.md`](scripts/DATA.md)).

## Privacy

This is a sanitized public copy. Portfolio files, account data, alert logs, emails and personal
details were removed. Owner names are replaced with "the owner". See [`SECURITY.md`](SECURITY.md).

## Disclaimer

Aether Vault is a research project. Nothing in this repository is financial, investment, tax or legal
advice, or an offer or solicitation to buy or sell any asset. Crypto assets are volatile and you can
lose all of your money. Past or simulated performance does not predict future results. The system is
recommend-only and does not execute trades.

## License

[MIT](LICENSE) © 2026 Aether Vault contributors.
