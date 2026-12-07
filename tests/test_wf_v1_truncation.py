"""(a) poison/truncation at block starts and (ad) day-level truncation, on a synthetic fixture repo.
(a): corrupt all data dated >= block start for 2018-04-01, 2022-04-01, 2025-04-01 -> byte-identical chosen options and
training outputs. (ad): >= 200 sampled decision closes (incl. 2018-04-01, 2016-12-05, 2022-01-02): truncating all data
dated after t leaves the decision, the orders and the idle-reversion counter at t unchanged."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import voters as VT, engine as EN, walkforward as WF, config as K  # noqa: E402

_G = {}


def _tf(o):
    return o.attrs.get("timeframe")


def transform(inp, cutoff: pd.Timestamp, mode: str, seed=0):
    """mode 'drop': remove rows dated > cutoff (hourly: ts >= cutoff + 1 day). mode 'poison': replace every value dated
    >= cutoff with random garbage (hourly ts >= cutoff 00:00 UTC)."""
    rng = np.random.default_rng(seed)
    out = {}

    def daily_mask(ix):
        ix = pd.DatetimeIndex(ix)
        ix = ix.tz_localize(None) if ix.tz is not None else ix
        return (ix > cutoff) if mode == "drop" else (ix >= cutoff)

    def hourly_mask(ix):
        ix = pd.DatetimeIndex(ix)
        lim = (cutoff + pd.Timedelta(days=1)) if mode == "drop" else cutoff
        return ix >= lim.tz_localize("UTC")

    def fix_series(s, m):
        if mode == "drop":
            r = s[~m]
        else:
            r = s.copy(); r[m] = rng.uniform(-1e3, 1e3, int(m.sum()))
        r.attrs = dict(s.attrs); return r

    def fix_frame(df, m, cols):
        if mode == "drop":
            r = df[~np.asarray(m)]
        else:
            r = df.copy()
            for c in cols:
                r.loc[np.asarray(m), c] = rng.uniform(0.5, 1e3, int(np.asarray(m).sum()))
        r.attrs = dict(df.attrs); return r

    out["candles"] = {a: fix_frame(D, daily_mask(D.index), ["open", "high", "low", "close", "volume"]) for a, D in inp["candles"].items()}
    for k in ("fng", "funding_d", "dtb3"):
        out[k] = fix_series(inp[k], daily_mask(inp[k].index))
    out["stable"] = fix_series(inp["stable"], daily_mask(inp["stable"].index))
    cm = inp["cm_cycle"]; out["cm_cycle"] = fix_frame(cm, daily_mask(cm.index), [c for c in cm.columns])
    out["schedule"] = inp["schedule"]
    for k, col in (("fund", "funding_rate"), ("oi", "sum_open_interest")):
        df = inp[k]; out[k] = fix_frame(df, hourly_mask(df["ts_utc"]), [col])
    lq = inp["liq"]; out["liq"] = fix_frame(lq, daily_mask(lq["ts_utc"]), ["value"])
    e3 = inp["e3"]; out["e3"] = fix_series(e3, hourly_mask(e3.index))
    return out


def _init():
    if "inp" in _G:
        return
    d = tempfile.mkdtemp(prefix="wfv1_tr_")
    ctx = S.build(d)
    _G["inp"] = VT.load_inputs(ctx)
    _G["cal"] = S.fixture_cal()


def _schedule(cal):
    """Settings change at each block start (exercises episode resets) - fixed pseudo-random, not selected."""
    rng = np.random.default_rng(42)
    sched = [(0, EN.Settings())]
    for lo, _hi in WF.blocks(cal):
        sched.append((lo, EN.Settings(top=K.SEARCH_SPACE_21[int(rng.integers(0, 9))], bot=K.SEARCH_SPACE_21[9 + int(rng.integers(0, 9))], h=int(rng.integers(0, 3)))))
    return sched


def _decision(inp, cal, t):
    V = VT.compute(inp, cal)
    mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
    sched = [s for s in _schedule(_G["cal"]) if s[0] <= t]
    res = EN.Engine(mkt, V).run(sched, 0, t)
    d = res.decisions[-1]
    return json.dumps(d, sort_keys=True, default=str)


def _trunc_one(t):
    _init()
    cal = _G["cal"]
    cut = cal[t]
    return t, _decision(transform(_G["inp"], cut, "drop"), cal[:t + 1], t)


class TestA_Poison(unittest.TestCase):
    def test_blocks(self):
        _init()
        cal, inp = _G["cal"], _G["inp"]
        V = VT.compute(inp, cal)
        mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
        eng = EN.Engine(mkt, V)
        for b in ("2018-04-01", "2022-04-01", "2025-04-01"):
            b_lo = cal.get_loc(pd.Timestamp(b))
            log1 = []; c1 = WF.select_block(eng, cal, b_lo, 25, log=log1)
            pin = transform(inp, pd.Timestamp(b), "poison", seed=7)
            V2 = VT.compute(pin, cal)
            mk2 = EN.Market.build(cal, {a: pin["candles"][a] for a in ("BTC", "ETH", "SOL")}, pin["dtb3"])
            log2 = []; c2 = WF.select_block(EN.Engine(mk2, V2), cal, b_lo, 25, log=log2)
            self.assertEqual(c1[0].key(), c2[0].key(), b)
            self.assertEqual(json.dumps(log1, sort_keys=True).encode(), json.dumps(log2, sort_keys=True).encode(), b)
            self.assertGreater(len(log1), 20)
            # the poison really changed later data
            self.assertFalse(np.array_equal(V.votes["PS"], V2.votes["PS"]) and np.array_equal(V.votes["W20"], V2.votes["W20"])
                             and np.array_equal(mkt.close["BTC"], mk2.close["BTC"], equal_nan=True))


class TestAD_DayTruncation(unittest.TestCase):
    def test_200_closes(self):
        _init()
        cal, inp = _G["cal"], _G["inp"]
        V = VT.compute(inp, cal)
        mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
        full = EN.Engine(mkt, V).run(_schedule(cal), 0, len(cal) - 1)
        must = [cal.get_loc(pd.Timestamp(d)) for d in ("2018-04-01", "2016-12-05", "2022-01-02")]
        rng = np.random.default_rng(2026)
        oos0 = cal.get_loc(pd.Timestamp(K.OOS_START))
        pool = [i for i in range(oos0, len(cal) - 1) if i not in must]
        # bias half the sample to closes where something happens (orders or an idle counter >= 25)
        busy = [d["i"] for d in full.decisions if (d["orders"] or d["idle"] >= 25) and d["i"] in set(pool)]
        chosen = set(must) | set(rng.choice(busy, size=min(100, len(busy)), replace=False).tolist())
        rest = [i for i in pool if i not in chosen]
        pick = sorted(chosen | set(rng.choice(rest, size=max(0, 210 - len(chosen)), replace=False).tolist()))
        self.assertGreaterEqual(len(pick), 200)
        with ProcessPoolExecutor(max_workers=min(6, os.cpu_count() or 2), initializer=_init) as ex:
            got = dict(ex.map(_trunc_one, pick, chunksize=4))
        bad = []
        for t in pick:
            want = json.dumps(full.decisions[t], sort_keys=True, default=str)
            if got[t] != want:
                bad.append((str(cal[t].date()), want[:300], got[t][:300]))
        self.assertEqual(bad, [], f"{len(bad)} of {len(pick)} closes changed under truncation: {bad[:3]}")
        print(f"(ad) {len(pick)} closes checked, {sum(1 for t in pick if full.decisions[t]['orders'])} with orders", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
