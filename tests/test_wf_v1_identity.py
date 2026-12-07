"""Pure frozen copies inside src/wf_v1 versus the live functions on pinned/synthetic fixtures (plan (ac)(2): pure copies
with line shas; Auditor 6423fe79 note 2: never call the live-path edge_v1 functions from wf_v1). The live modules are
imported here, in the test process only, never by wf_v1."""
import hashlib
import inspect
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_ASSET_BLOCKS = ROOT / "src/asset_blocks.py"
_NO_AB = "live src/asset_blocks.py is not in the public copy (it reads live portfolio files)"
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import pure_blocks as PB, pure_e3 as PE, pure_v5 as P5, pure_trend as PTR, peers as PR, voters as VT  # noqa: E402

FIX = {}


def setUpModule():
    d = tempfile.mkdtemp(prefix="wfv1_id_")
    ctx = S.build(d)
    FIX.update(ctx=ctx, inp=VT.load_inputs(ctx), cal=S.fixture_cal())


def _src_sha(mod, name):
    return hashlib.sha256(inspect.getsource(getattr(mod, name)).encode()).hexdigest()


class TestProvenance(unittest.TestCase):
    """Each copied function's recorded sha equals the sha of the live source today and of the copy's own source."""

    def _check(self, pure, live_mods):
        for name, file, a, b, sha in pure.PROVENANCE:
            live = live_mods[file]
            self.assertEqual(_src_sha(live, name), sha, f"live {file}:{name} changed since the copy")
            self.assertEqual(_src_sha(pure, name), sha, f"copy of {name} differs from the recorded source")
            lines, start = inspect.getsourcelines(getattr(live, name))
            self.assertEqual((start, start + len(lines) - 1), (a, b))

    @unittest.skipUnless(_ASSET_BLOCKS.exists(), _NO_AB)
    def test_blocks(self):
        import asset_blocks
        self._check(PB, {"src/asset_blocks.py": asset_blocks, **{f: __import__(f[4:-3].replace("/", ".") , fromlist=["x"]) for f in {p[1] for p in PB.PROVENANCE} if f != "src/asset_blocks.py"}})

    def test_e3(self):
        import edge_v1
        self._check(PE, {"src/edge_v1.py": edge_v1})

    def test_v5(self):
        import cycle, data
        self._check(P5, {"src/cycle.py": cycle, "src/data.py": data})
        import strategy_v5
        self.assertEqual(hashlib.sha256(inspect.getsource(strategy_v5.CycleAltStrategy._wmean).encode()).hexdigest(),
                         "841b901b42478535450183e3ad1d65bfcce39760dedaac5aa6b7eadd622c7dfa")

    def test_trend(self):
        from cs_v03 import signals
        self._check(PTR, {"src/cs_v03/signals.py": signals})


class TestIdentityOnFixture(unittest.TestCase):
    @unittest.skipUnless(_ASSET_BLOCKS.exists(), _NO_AB)
    def test_score_frame_and_ledger_functions(self):
        import asset_blocks as AB
        D = FIX["inp"]["candles"]["AAA"] if "AAA" in FIX["inp"]["candles"] else None
        from wf_v1 import inputs as IO
        D = IO.load_candles(FIX["ctx"], "AAA"); Db = FIX["inp"]["candles"]["BTC"]
        Fb_live, Fb_pure = AB.score_frame(Db, None), PB.score_frame(Db, None)
        pd.testing.assert_frame_equal(Fb_live, Fb_pure)
        pd.testing.assert_frame_equal(AB.score_frame(D, Fb_live), PB.score_frame(D, Fb_pure))
        for day in D.index[[400, 900, 1500]]:
            self.assertEqual(AB.ma200_level(D, day), PB.ma200_level(D, day))
            self.assertEqual(AB.ma200w_level(D, day), PB.ma200w_level(D, day))
            self.assertEqual(AB.confirmed_swings(D, day, "low"), PB.confirmed_swings(D, day, "low"))
        rungs = [dict(price=10.0, sources=["a"]), dict(price=9.0, sources=["b"]), dict(price=8.0, sources=["c"])]
        mk = lambda: [dict(asset="AAA", buy_rungs=[dict(r) for r in rungs], tier="Low", B=0.7),
                      dict(asset="BBB", buy_rungs=[dict(r) for r in rungs[:2]], tier="Low", B=0.55)]
        c1, c2 = mk(), mk()
        self.assertEqual(AB.allocate_buy_rungs(c1, 20000.0), PB.allocate_buy_rungs(c2, 20000.0))
        self.assertEqual([c["card_committed"] for c in c1], [c["card_committed"] for c in c2])
        for tier in ("Low", "Medium", "High"):
            self.assertEqual(AB.split_weights(tier, 3), PB.split_weights(tier, 3))
            self.assertEqual(AB.first_tranche_dollars(tier, 20000.0), PB.first_tranche_dollars(tier, 20000.0))
            self.assertEqual(AB.requested_rung_dollars(rungs, tier, 5000.0), PB.requested_rung_dollars(rungs, tier, 5000.0))
        self.assertEqual(AB.cash_weight({"B": 0.6}), PB.cash_weight({"B": 0.6}))

    def test_coinview_matches_frozen_functions(self):
        from wf_v1 import inputs as IO
        D = IO.load_candles(FIX["ctx"], "AAA"); cal = FIX["cal"]
        cv = PR.CoinView(cal, D, PB.score_frame(FIX["inp"]["candles"]["BTC"], None))
        for day in D.index[[500, 1000, 1700]]:
            i = cal.get_loc(day)
            self.assertAlmostEqual(cv.ma200[i], PB.ma200_level(D, day))
            w = PB.ma200w_level(D, day)
            if w is None:
                self.assertTrue(np.isnan(cv.ma200w[i]))
            else:
                self.assertAlmostEqual(cv.ma200w[i], w)

    def test_e3_premium_matches_edge_v1_rule(self):
        """wf_v1.e3_premium on pinned-style inputs equals edge_v1's premium_series/usdt_rate rule (clip 0.8-1.2 per
        leg, median over legs present, no fill) computed here from the same synthetic frames."""
        inp = FIX["inp"]; ctx = FIX["ctx"]
        from wf_v1 import inputs as IO, config as K
        cb = IO.load_hourly_close(ctx, "e3_coinbase_btc_1h"); bn = IO.load_hourly_close(ctx, "e3_vision_btc_1h")
        legs = {n: IO.load_hourly_close(ctx, n) for n in K.USDT_PINS}
        idx = pd.date_range(cb.index[0], cb.index[-1], freq="h")
        rs = []
        for src, u in legs.items():
            x = u["close"]; rs.append(x[(x >= 0.8) & (x <= 1.2)].rename(src))
        U = pd.concat(rs, axis=1, sort=True).reindex(idx).median(axis=1, skipna=True)
        ref = cb["close"].reindex(idx) / (bn["close"].reindex(idx) * U) - 1
        got = VT.e3_premium(cb, bn, legs)
        pd.testing.assert_series_equal(got, ref, check_names=False)
        self.assertTrue((legs["e3_usdt_bitstamp_1h"]["close"] > 1.2).any())       # the out-of-clip print exists and is dropped

    def test_e3_state_machine_identity(self):
        import edge_v1
        prem = FIX["inp"]["e3"]
        v1, _ = edge_v1.sig_e3(None, prem); v2, _ = PE.sig_e3(None, prem)
        for k in v1:
            np.testing.assert_array_equal(v1[k], v2[k])
        s = 5000
        np.testing.assert_array_equal(edge_v1.state_machine(v1, s, "FULL"), PE.state_machine(v2, s, "FULL"))

    def test_v5_identity(self):
        import cycle, data
        cal = FIX["cal"]; inp = FIX["inp"]
        ext = pd.DataFrame(index=cal)
        ext["fng"] = data._avail(inp["fng"], 0, cal, None, ffill_limit=3)
        ext["funding_btc"] = data._avail(inp["funding_d"], 0, cal, None, ffill_limit=3)
        pd.testing.assert_frame_equal(cycle.cycle_signals(inp["cm_cycle"], ext, cal), P5.cycle_signals(inp["cm_cycle"], ext, cal))
        self.assertEqual(data.LAGS["fng"], P5.V5_LAGS["fng"]); self.assertEqual(data.LAGS["funding"], P5.V5_LAGS["funding"])

    def test_trend_identity(self):
        from cs_v03 import signals
        cal = FIX["cal"]; b = FIX["inp"]["candles"]["BTC"]
        close = VT.on_cal(b["close"], cal)
        for a, c in zip(signals.weekly_cross(close, cal, 20), PTR.weekly_cross(close, cal, 20)):
            np.testing.assert_array_equal(a, c)
        np.testing.assert_array_equal(signals.ath_within(close, 365), PTR.ath_within(close, 365))

    def test_pure_copies_read_no_file(self):
        import builtins
        opened = []
        orig = builtins.open
        builtins.open = lambda *a, **k: (opened.append(a[0]), orig(*a, **k))[1]
        try:
            D = FIX["inp"]["candles"]["BTC"]
            PB.score_frame(D, None); PB.ma200_level(D, D.index[600]); PB.confirmed_swings(D, D.index[600])
            PE.sig_e3(None, FIX["inp"]["e3"])
        finally:
            builtins.open = orig
        self.assertEqual(opened, [])


if __name__ == "__main__":
    unittest.main()
