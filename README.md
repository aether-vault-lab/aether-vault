# Aether Vault

**A recommend-only crypto research system, built and run by a team of Grok Bot agents, with a written
pre-registration, frozen code, independent auditor sign-off and walk-forward testing.**

> **Research only. Not financial advice.** Aether Vault produces recommendations and research. It never
> places trades and never connects to an exchange with trading permissions. Backtest results are
> historical simulations, not a promise of future returns. See [Disclaimer](#disclaimer).

> **Honest framing.** Aether Vault is a multi-agent research workflow. A team of Grok Bot agents plans,
> codes, tests, audits and writes up the work, and a human owner approves every run and every change.
> It is **not** an application built on the xAI API: no code in this repository calls the Grok API.

---

## What it is

Aether Vault tries to answer one question honestly: **can a rules-based crypto strategy beat simply
holding Bitcoin, after costs and taxes, without fooling itself?**

It has two decision layers:
1. **BTC cycle layer.** Top and bottom scores built from on-chain valuation (MVRV, MVRV-Z, Puell),
   technical measures (Mayer multiple, Pi-Cycle, 200-week average), sentiment (Fear & Greed), funding
   and halving timing. It scales out near tops and back in near bottoms.
2. **Alt opportunity / rotation layer.** Looks for emerging leaders against BTC, with strict liquidity
   rules, delisted coins included to reduce survivorship bias, and caps on how often it trades.

Every decision uses only data that was available on that day. Most days there is no trade, and every
trade has a written reason.

## Multi-agent architecture

Each agent has one job, and no agent grades its own work.

| Agent | Role |
|---|---|
| **AV Coordinator** | Plans the work, versions every model, writes the plain-English summaries and relays owner decisions |
| **AV Quant** | Designs and runs walk-forward, holdout and multi-seed studies; computes the statistics |
| **AV Researcher** | Proposes new hypotheses in a fixed template: signal, source, publication lag, expected sign |
| **AV Data Engineer** | Downloads public data, pins inputs by sha256, records sources, lags and revisions |
| **AV Strategist** | Turns model output into daily "no action / buy / sell / rotate" cards with reasons (recommend-only) |
| **AV Auditor** | The skeptic. Reviews plans and code before a run, reproduces results afterwards, and can veto |
| **AV Tax & Risk** | Lot selection, short- vs long-term timing, drawdown and taxable-event limits |
| **AV Narrative Analyst** | Logs timestamped news and sentiment calls so they can be scored later, never by itself |
| **AV Portfolio Manager** | Relays the owner's decisions and keeps the live advisory side separate from the research |

Earlier designs also used a Cycle Analyst, an Alt Scout and a Whale Watcher (see `docs/DESIGN.md`).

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

Stitched out-of-sample test, 35 calendar quarters, **pre-tax** (US taxes are not modelled):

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

## Roadmap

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

### Self-improvement loop (planned)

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

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# Tests run on a synthetic fixture (random seeded data); no market data needed
python3 -m unittest tests.test_wf_v1_ac tests.test_wf_v1_core tests.test_wf_v1_identity \
  tests.test_wf_v1_lags tests.test_wf_v1_loader_o tests.test_wf_v1_truncation \
  tests.test_wf_v1_unknown_dates tests.test_wf_v1_d3 tests.test_guards_a3_fixes \
  tests.test_guards_citation tests.test_guards_dsr tests.test_guards_gate \
  tests.test_guards_ledger tests.test_lookahead tests.test_lookahead_v5 \
  tests.test_lookahead_v6 tests.test_audit_v5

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

## Why more Grok capacity helps

The research loop is limited by how many careful agent-hours it can run:
- Each new idea needs a written pre-registration, an Auditor review, frozen code, a run and a results
  review.
- About 47,000 variants have already been tried, so every new idea has to clear a high luck bar, and
  testing it properly takes many runs.
- Forward tracking, weekly scorecards, the quarterly refit and daily data checks all run continuously.

More Grok capacity means more parallel research, auditing and data work, run with the same discipline,
without cutting the review steps that keep the results honest.

## Disclaimer

Aether Vault is a research project. Nothing in this repository is financial, investment, tax or legal
advice, or an offer or solicitation to buy or sell any asset. Crypto assets are volatile and you can
lose all of your money. Past or simulated performance does not predict future results. The system is
recommend-only and does not execute trades.

## License

[MIT](LICENSE) © 2026 Aether Vault contributors.
