"""Report tables (pre-tax only): book vs buy-and-hold BTC in USD and BTC units, taxable events per year and segment,
the buy-back comparison and the 'What we learned' skeleton filled with code-computed facts (plan 9.5, 9.10, 9.11, 9.13)."""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from . import constants as K, stats

SEG_LABEL = {"development": "development (report-only, no fitting)", "proving": "round-1 proving (C3)",
             "holdout": "holdout (sealed against this plan's returns only; design-contaminated)"}


def perf_row(seg, name) -> dict:
    r = seg["books"][name]; bh = seg["books"]["BH"]
    a = np.diff(np.log(r["nav"])) - np.diff(np.log(bh["nav"]))
    yrs = seg["T"] / 365.0
    return dict(segment=SEG_LABEL[seg["segment"]], book=name, T=seg["T"],
                end_usd_per_1usd=float(r["nav"][-1]), bh_end_usd_per_1usd=float(bh["nav"][-1]),
                end_btc_units_per_1btc=float(r["units"][-1]), bh_btc_units=1.0,
                active_log_return=float(a.sum()), active_sharpe_yr=stats.sharpe_daily(a) * math.sqrt(365),
                cagr_usd=float(r["nav"][-1] ** (1 / yrs) - 1) if yrs > 0 else float("nan"),
                maxdd_usd=stats.maxdd(r["nav"]), bh_maxdd_usd=stats.maxdd(bh["nav"]), pre_tax=True)


def taxable_events(seg, name) -> pd.DataFrame:
    """Disposals: BTC->cash, BTC->coin, coin->BTC, coin->coin, coin->cash, delist exits (plan 9.11). Counts only."""
    r = seg["books"][name]; rows = []
    if name in ("BH",) or name.startswith("v5-") or name in ("P-BTC", "E0-BTC", "E2-BTC") or name.startswith("BB-"):
        for f in r["fills"]:
            if f["side"] == "sell":
                rows.append(dict(date=f["date"], asset="BTC", kind="BTC->cash"))
    elif name == "P-ALT":
        for s, sl in r["sleeves"].items():
            for f in sl["fills"]:
                rows.append(dict(date=f["date"], asset=s if f["side"] == "sell" else "BTC",
                                 kind="delist exit" if f.get("delist") else ("coin->BTC" if f["side"] == "sell" else "BTC->coin"), coin=s))
    elif name == "RC":
        for f in r["fills"]:
            if f.get("taxable"):
                rows.append(dict(date=f["date"], asset=f["asset"], kind="delist exit" if f.get("delist") else f"{'BTC' if f['asset'] == 'BTC' else 'coin'}->x"))
    df = pd.DataFrame(rows, columns=["date", "asset", "kind", "coin"])
    if len(df):
        df["year"] = pd.DatetimeIndex(df["date"]).year
    df["segment"] = SEG_LABEL[seg["segment"]]; df["book"] = name
    return df


def tax_table(seg, books) -> pd.DataFrame:
    frames = [taxable_events(seg, b) for b in books if b in seg["books"]]
    df = pd.concat(frames) if frames else pd.DataFrame()
    if not len(df):
        return pd.DataFrame(columns=["segment", "book", "year", "kind", "events"])
    return df.groupby(["segment", "book", "year", "kind"]).size().rename("events").reset_index()


def buyback_table(seg_by_rule: dict) -> pd.DataFrame:
    """Section 9.13 rules (a) backstop, (b) reversal, (c) levels on P-BTC; NOT FOR SELECTION in round 1."""
    rows = []
    for rule, seg in seg_by_rule.items():
        r = seg["books"]["P-BTC"]; E = r["E"]; d = pd.DatetimeIndex(seg["dates"])
        sells = [f for f in r["fills"] if f["side"] == "sell"]; buys = [f for f in r["fills"] if f["side"] == "buy"]
        avg_sell = (sum(f["units"] * f["price"] for f in sells) / sum(f["units"] for f in sells)) if sells else None
        rows.append(dict(rule=rule, segment=SEG_LABEL[seg["segment"]], label="NOT FOR SELECTION", days_out_of_btc=int((E < 0.999).sum()),
                         reentries=[(str(pd.Timestamp(f["date"]).date()), round(f["price"], 2)) for f in buys],
                         avg_sell_price=avg_sell, end_btc_units=float(r["units"][-1]), no_sell_btc_units=1.0,
                         taxable_events=len(sells)))
    return pd.DataFrame(rows)


def what_we_learned(facts: dict) -> str:
    """Skeleton with code-computed facts only; ranked ideas are a placeholder for the team (plan 9.10)."""
    L = ["## What we learned (report-only; NOT FOR SELECTION; nothing here changes N, the gates or the run)", "",
         "### 1. Helped or hurt (code-computed leave-one-family-out rows, round-1 proving only)"]
    for k, v in sorted(facts.get("lofo", {}).items(), key=lambda kv: kv[1]):
        L.append(f"- dropping {k}: active log return changes by {v:+.4f}")
    if "halves" in facts:
        L.append(f"- price-only steps (C-1 half/all) vs thirds counterfactual (E-5 row): {facts['halves']}")
    L += ["", "### 2. Where the model was wrong (code-computed event table)"]
    for e in facts.get("events", []):
        L.append(f"- {e['book']} {e['name']}: {e['result']} (E0={e['E0']}, E1={e['E1']})")
    L += ["", "### 3. Ideas to try next (ranked; written by the team after reading the tables; each names data we have,",
          "coverage start, lag, first-published or not, expected value and reasoning; enters only a future pre-registered plan)",
          "1. <placeholder>", "2. <placeholder>", "3. <placeholder>", "",
          "Guardrails: holdout entries are NON-BLIND; round-2 entries are NON-BLIND to C3; F is never cited as support."]
    return "\n".join(L)
