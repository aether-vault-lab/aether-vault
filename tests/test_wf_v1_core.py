"""wf_v1 unit and property tests on synthetic fixtures only (plan v17 section 12 letters). No real-history replay,
no strategy P&L on real data. Letters: b d e g h i j k l m n p r s t u v w x y aa ab + placeholders."""
import inspect
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_UPI_CANDLE = ROOT / "history/snapshots/cs_v02_frozen/universe/cb_UPI.csv"
_NO_UPI = "pinned UPI candle file (public Coinbase market data) is not bundled in the public copy"
_GOV_MANIFEST = ROOT / "prereg-registry/MANIFEST.jsonl"
_NO_MAN = "governance manifest prereg-registry/MANIFEST.jsonl is not in the public copy (it contains private contact details)"
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import config as K, inputs as IO, voters as VT, engine as EN, walkforward as WF, stats as ST  # noqa: E402
from wf_v1 import labeler as LB, held as HD, plan_text as PT  # noqa: E402

FIX = {}


def setUpModule():
    d = tempfile.mkdtemp(prefix="wfv1_fix_")
    ctx = S.build(d)
    inp = VT.load_inputs(ctx)
    cal = S.fixture_cal()
    V = VT.compute(inp, cal)
    mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
    FIX.update(root=d, ctx=ctx, inp=inp, cal=cal, V=V, mkt=mkt)


def rand_voters(cal, seed, p=0.15):
    """Random voter states (property tests): every vote, ERO and co-sign drawn at random; ratio states from candles."""
    rng = np.random.default_rng(seed)
    V0 = FIX["V"]
    votes = {k: rng.random(len(cal)) < p for k in VT.ALL_VOTERS}
    return VT.Voters(cal=cal, votes=votes, ero=rng.random(len(cal)) < 0.2, c4=np.zeros(len(cal), bool),
                     cosign=rng.random(len(cal)) < 0.3, ratio=V0.ratio, meta=V0.meta)


def fixed_voters(cal, top_on=(), bot_on=(), ero=None, cosign=None):
    V0 = FIX["V"]
    votes = {k: np.zeros(len(cal), bool) for k in VT.ALL_VOTERS}
    for name, lo, hi in top_on + bot_on:
        votes[name][lo:hi] = True
    z = np.zeros(len(cal), bool)
    return VT.Voters(cal=cal, votes=votes, ero=z.copy() if ero is None else ero, c4=z.copy(),
                     cosign=z.copy() if cosign is None else cosign, ratio=V0.ratio, meta=V0.meta)


# ---------------------------------------------------------------- (b) labeler garbage
class TestB_LabelerGarbage(unittest.TestCase):
    def test_selection_ignores_labeler(self):
        cal, eng = FIX["cal"], EN.Engine(FIX["mkt"], FIX["V"])
        b = WF.blocks(cal)[12][0]
        log1 = []; c1 = WF.select_block(eng, cal, b, 25, log=log1)
        orig = LB.zigzag
        try:
            LB.zigzag = lambda *a, **k: [(0, "garbage", 0)] * 999
            log2 = []; c2 = WF.select_block(eng, cal, b, 25, log=log2)
        finally:
            LB.zigzag = orig
        self.assertEqual(c1[0].key(), c2[0].key())
        self.assertEqual(json.dumps(log1, sort_keys=True).encode(), json.dumps(log2, sort_keys=True).encode())

    def test_no_labeler_import_in_tuning_code(self):
        for f in ("engine.py", "walkforward.py", "voters.py", "secondary.py"):
            self.assertNotIn("labeler", (ROOT / "src/wf_v1" / f).read_text())


# ---------------------------------------------------------------- (d) loader
class TestD_Loader(unittest.TestCase):
    def test_truncate_dedup_canon(self):
        ctx = FIX["ctx"]
        D = IO.load_candles(ctx, "BTC")
        self.assertLessEqual(D.index.max(), pd.Timestamp(ctx.data_end))
        self.assertTrue(D.index.is_unique)

    def test_first_row_wins_and_canon_mismatch_refuses(self):
        d = tempfile.mkdtemp(); ctx = S.build(d)
        m = ctx.candle_manifest()["ETH"]
        p = Path(d) / m["pin_file"]
        txt = p.read_text().splitlines()
        dup = txt[5].split(","); dup[4] = "999999"
        p.write_text("\n".join(txt[:6] + [",".join(dup)] + txt[6:]) + "\n")
        with self.assertRaises(IO.PinError):          # file sha no longer matches the manifest
            IO.load_candles(ctx, "ETH")
        import hashlib
        b = p.read_bytes()
        ctx._manifest["ETH"] = dict(m, pin_file_sha256=hashlib.sha256(b).hexdigest())
        D = IO.load_candles(ctx, "ETH")                # duplicate date ignored (first row wins) -> canon unchanged
        self.assertNotEqual(D["close"].iloc[4], 999999.0)
        rows = txt[1:]; rows[10] = rows[10].replace(rows[10].split(",")[4], "1.0", 1)
        p.write_text("\n".join([txt[0]] + rows) + "\n")
        ctx._manifest["ETH"] = dict(m, pin_file_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        with self.assertRaises(IO.PinError):
            IO.load_candles(ctx, "ETH")

    def test_forbidden_prefix(self):
        for bad in ("history/coinbase_BTC.csv", "history/universe/cb_BTC.csv", "history/hourly/raw/x.parquet", "../x", "/etc/passwd"):
            with self.assertRaises(IO.PinError):
                IO._check_path(bad)

    def test_sidecar_crosscheck(self):
        d = tempfile.mkdtemp(); ctx = S.build(d)
        rel = ctx.pins["kraken_liq"][0] + ".sha256"
        (Path(d) / rel).write_text("0" * 64 + "  x\n")
        with self.assertRaises(IO.PinError):
            IO.read_pinned(ctx, "kraken_liq")


# ---------------------------------------------------------------- (e) ath_prior
class TestE_AthPrior(unittest.TestCase):
    def test_rejected(self):
        with self.assertRaises(VT.AthPriorError):
            VT.daily_features(FIX["inp"]["candles"]["BTC"], ath_prior=1.0)
        self.assertNotIn("ath_prior=", "".join(l for l in (ROOT / "src/wf_v1/voters.py").read_text().splitlines()
                                               if "daily_mode_features(" in l or "daily_stats(" in l))


# ---------------------------------------------------------------- (g) C4 absent from the primary gate
class TestG_C4Absent(unittest.TestCase):
    def test_ero_is_c1_c2_c3(self):
        V = FIX["V"]
        np.testing.assert_array_equal(V.ero, V.meta["c1"] & V.meta["c2"] & V.meta["c3"])
        inp = dict(FIX["inp"]); s = inp["stable"] * 0 + 1.0; s.attrs["timeframe"] = "daily"
        inp["stable"] = s
        V2 = VT.compute(inp, FIX["cal"])
        np.testing.assert_array_equal(V.ero, V2.ero)


# ---------------------------------------------------------------- (h) holding clip property
class TestH_HoldingClip(unittest.TestCase):
    def test_random_sequences(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        for seed in range(12):
            V = rand_voters(cal, seed)
            st = EN.Settings(top=K.SEARCH_SPACE_21[seed % 9], bot=K.SEARCH_SPACE_21[9 + seed % 9], h=seed % 3)
            eng = EN.Engine(mkt, V)
            res = eng.run([(0, st)], 0, len(cal) - 1)
            units = {a: 0.0 for a in ("BTC", "ETH", "SOL")}; cash = K.START_NAV
            for f in res.fills:
                self.assertTrue(mkt.real[f["asset"]][f["i"]])
                self.assertAlmostEqual(f["price"], mkt.open[f["asset"]][f["i"]])        # t+1 (or next real) open
                if f["side"] == "sell":
                    self.assertLessEqual(f["units"], units[f["asset"]] + 1e-9)
                    units[f["asset"]] -= f["units"]
                else:
                    units[f["asset"]] += f["units"]
                self.assertGreaterEqual(min(units.values()), -1e-9)
            for d in res.decisions:
                for a, side, amt, tag in d["orders"]:
                    self.assertGreaterEqual(amt, 0)
            self.assertTrue(np.all(np.isfinite(res.nav)) and np.all(res.nav > 0))

    def test_fill_is_after_decision(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        V = rand_voters(cal, 99)
        res = EN.Engine(mkt, V).run([(0, EN.Settings())], 0, len(cal) - 1)
        dec_days = {d["i"] for d in res.decisions if d["orders"]}
        for f in res.fills:
            self.assertTrue(any(f["i"] - k in dec_days for k in range(1, K.FILL_WAIT_BARS + 1)))


# ---------------------------------------------------------------- (i) delisting haircut
class TestI_Delist(unittest.TestCase):
    """Plan L63 / test (i), Auditor memo 1a455f24 MUST 1: closed to cash at last real close x 0.5 at the close of the
    3rd missing bar (j + 3); tagged fill; no units remain; listed-life gaps never haircut; same timing in B-LEDGER."""

    def _setup(self):
        from wf_v1.secondary import Secondary
        ctx, cal = FIX["ctx"], FIX["cal"]
        mem, iv = IO.load_universe_asof(ctx)
        cand = {a: IO.load_candles(ctx, a) for a in IO.candle_tickers(ctx)}
        mk2 = EN.Market.build(cal, cand, FIX["inp"]["dtb3"])
        sec = Secondary(cal, cand, {d: s - {"BTC", "ETH", "SOL"} for d, s in mem.items()}, mk2.dv30, iv)
        return cal, mk2, sec

    def test_haircut_after_last_real_plus_3(self):
        cal, mk2, sec = self._setup()
        j = cal.get_loc(pd.Timestamp("2021-01-15"))
        self.assertEqual(sec.delist_idx["DDD"], j)
        self.assertFalse(sec.haircut("DDD", j + 2))
        self.assertTrue(sec.haircut("DDD", j + 3))
        for i in range(1495, 1520):                    # BBB listed-life gap: never haircut
            self.assertFalse(sec.haircut("BBB", i))
        self.assertNotIn("ETH", sec.alts); self.assertNotIn("SOL", sec.alts); self.assertNotIn("BTC", sec.alts)

    def test_engine_closes_to_cash_with_tagged_fill(self):
        cal, mk2, sec = self._setup()
        j = cal.get_loc(pd.Timestamp("2021-01-15"))
        eng = EN.Engine(mk2, FIX["V"], secondary=sec)
        bk = EN.Book(cash=0.0, units={a: 0.0 for a in list(eng.assets) + sec.alts})
        bk.units["DDD"] = 2.0
        bk.pending = [EN.Order(asset="DDD", side="sell", amount=1.0, decided=j + 1, tag="x")] if hasattr(EN, "Order") else []
        last = float(mk2.close["DDD"][j])
        self.assertTrue(np.isfinite(last))
        for i in (j + 1, j + 2):
            fills = []; eng._delist(bk, i, fills)
            self.assertEqual(fills, []); self.assertEqual(bk.units["DDD"], 2.0)
        fills = []
        eng._delist(bk, j + 3, fills)
        self.assertEqual(bk.units["DDD"], 0.0)
        self.assertAlmostEqual(bk.cash, 2.0 * last * 0.5 * (1 - K.COST))            # INTERP-12
        self.assertEqual(len(fills), 1)
        self.assertEqual(fills[0]["tag"], K.DELIST_TAG); self.assertEqual(fills[0]["last_real_index"], j)
        self.assertAlmostEqual(fills[0]["value"], 2.0 * last * 0.5 * (1 - K.COST))
        self.assertEqual([o for o in bk.pending if o.asset == "DDD"], [])
        nv, vals = eng._mark(bk, j + 3)
        self.assertNotIn("DDD", vals); self.assertAlmostEqual(nv, bk.cash)
        fills = []; eng._delist(bk, j + 4, fills); self.assertEqual(fills, [])   # once only

    def test_b_ledger_same_timing(self):
        from types import SimpleNamespace
        from unittest import mock
        from wf_v1 import peers as PRm
        n = 30; j = 20
        cal = pd.date_range("2021-01-01", periods=n, freq="D")
        real = np.ones(n, bool); real[j + 1:] = False
        close = np.where(real, 100.0, np.nan); low = np.where(real, 90.0, np.nan)
        last_real = np.array([min(i, j) for i in range(n)])
        D = pd.DataFrame({"open": close, "high": close, "low": low, "close": close}, index=cal)
        Bv = np.where(np.arange(n) < 16, 0.30, 0.60)            # crosses up through 0.40 / 0.50 at i = 16
        cv = SimpleNamespace(realmask=real, low=low, close=close, last_real=last_real, B=Bv,
                             S=np.full(n, 0.30), bcount=np.full(n, 3), D=D, atr_pct=np.full(n, np.nan),
                             ma200=np.full(n, np.nan), ma200w=np.full(n, np.nan))
        members = {d: {"DDD"} for d in cal[:j + 1]}

        def alloc(cards, cash):
            for c in cards:
                c["buy_alloc"] = [dict(committed=1000.0, rung=dict(price=95.0))]
        with mock.patch.object(PRm.PB, "build_candidates", return_value=[1]), \
             mock.patch.object(PRm.PB, "pick_rungs", return_value=[dict(price=95.0)]), \
             mock.patch.object(PRm.PB, "confirmed_swings", return_value=[]), \
             mock.patch.object(PRm.PB, "invalidation_price", return_value=None), \
             mock.patch.object(PRm.PB, "cash_weight", return_value=1.0), \
             mock.patch.object(PRm.PB, "allocate_buy_rungs", side_effect=alloc):
            nav, fills = PRm.b_ledger(cal, {"DDD": cv}, members, 15, n - 1, delist_idx={"DDD": j})
        buys = [f for f in fills if f.get("tag") != K.DELIST_TAG]
        dl = [f for f in fills if f.get("tag") == K.DELIST_TAG]
        self.assertTrue(buys)
        self.assertEqual(len(dl), 1); self.assertEqual(dl[0]["i"], j + 3); self.assertEqual(dl[0]["last_real_index"], j)
        u = sum(1000.0 * (1 - K.COST) / 95.0 for _ in buys)
        self.assertAlmostEqual(dl[0]["value"], u * 100.0 * 0.5 * (1 - K.COST), places=6)   # INTERP-12
        cash_after = 20000.0 - 1000.0 * len(buys) + u * 100.0 * 0.5 * (1 - K.COST)
        self.assertAlmostEqual(nav[(j + 3) - 15], cash_after, places=6)
        self.assertAlmostEqual(nav[(j + 2) - 15], 20000.0 - 1000.0 * len(buys) + u * 100.0, places=6)   # marked, not cut


    def test_interp12_delist_fee(self):
        """INTERP-12: the close-out pays the ordinary 0.5% per-side cost on top of the 50% haircut; lambda is not a cash
        cost (it enters J per event), and the tagged close-out fill counts as one event."""
        from wf_v1.secondary import delist_close
        from wf_v1 import walkforward as WF
        self.assertEqual(K.COST, 0.005)
        self.assertAlmostEqual(delist_close(3.0, 10.0), 3.0 * 10.0 * 0.5 * 0.995, places=12)
        self.assertAlmostEqual(delist_close(3.0, 10.0, cost=0.01), 3.0 * 10.0 * 0.5 * 0.99, places=12)
        self.assertEqual(delist_close(0.0, 10.0), 0.0); self.assertEqual(delist_close(1.0, float("nan")), 0.0)
        self.assertIn("INTERP-12", EN.INTERPRETATIONS)
        fills = [dict(i=5, asset="DDD", tag=K.DELIST_TAG, value=1.0), dict(i=5, asset="BTC", value=1.0)]
        self.assertEqual(WF.events(fills, 0, 10), 2)

# ---------------------------------------------------------------- (j) N and bars
class TestJ_Bars(unittest.TestCase):
    def test_bars(self):
        for N, sd, want in ((216, 0.235, 1.2152), (216, 0.40, 1.6762), (216, 0.60, 2.2351),
                            (165, 0.235, 1.1944), (165, 0.40, 1.6407), (165, 0.60, 2.1819)):
            self.assertAlmostEqual(ST.bar(N, 3163, sd), want, places=4)
        self.assertEqual(K.T_RETURNS, 3163)

    def test_runner_reads_N_from_ledger(self):
        src = (ROOT / "src/wf_v1/runner.py").read_text()
        self.assertIn("read_N_bar()", src)
        self.assertNotIn("216", src)


# ---------------------------------------------------------------- (k) 7-day gap and (l) once per episode
class TestK_Gap(unittest.TestCase):
    def test_same_asset_gap(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        for seed in range(8):
            res = EN.Engine(mkt, rand_voters(cal, 100 + seed, p=0.3)).run([(0, EN.Settings(h=seed % 3))], 0, len(cal) - 1)
            last = {}
            for f in sorted(res.fills, key=lambda f: f["i"]):
                if f["tag"] == "rotation_buy":                 # second order of a rotation at the same open
                    pass
                if f["asset"] in last and last[f["asset"]] != f["i"]:
                    self.assertGreaterEqual(f["i"] - last[f["asset"]], K.SAME_ASSET_GAP_DAYS)
                last[f["asset"]] = f["i"]


class TestL_OncePerEpisode(unittest.TestCase):
    def test_derisk_tranches(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        i0 = cal.get_loc(pd.Timestamp("2019-01-01"))
        V = fixed_voters(cal, top_on=(("TT", i0, i0 + 90), ("SMA10", i0, i0 + 90)))
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=0))], 0, i0 + 120, start="btc")
        sells = [f for f in res.fills if f["side"] == "sell"]
        self.assertEqual(len(sells), 1)                       # m = 2 = k -> one tranche, never repeated
        w_after = res.weights[sells[0]["i"] - res.i0]["BTC"]
        self.assertAlmostEqual(w_after, 0.75, delta=0.03)

    def test_running_max_adds_tranche(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        i0 = cal.get_loc(pd.Timestamp("2019-01-01"))
        V = fixed_voters(cal, top_on=(("TT", i0, i0 + 90), ("SMA10", i0, i0 + 90), ("E3", i0 + 20, i0 + 22)))
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=0))], 0, i0 + 120, start="btc")
        sells = [f for f in res.fills if f["side"] == "sell"]
        self.assertEqual(len(sells), 2)                       # m rises to 3 -> exactly one more tranche
        self.assertAlmostEqual(res.weights[sells[1]["i"] - res.i0].get("BTC", 0), 0.50, delta=0.05)


# ---------------------------------------------------------------- (m) co-sign
class TestM_Cosign(unittest.TestCase):
    def test_fng_lag_windows_and_funding_start(self):
        cal = pd.date_range("2019-06-01", "2019-12-31", freq="D")
        fng = pd.Series(50.0, index=cal); fng.attrs["timeframe"] = "daily"
        fng[pd.Timestamp("2019-07-01")] = 5.0
        fd = pd.Series(np.linspace(1, 0.5, len(cal)), index=cal); fd.attrs["timeframe"] = "daily"
        cs, l1, l2 = VT.cosign(fng, fd, cal)
        i = cal.get_loc(pd.Timestamp("2019-07-01"))
        self.assertFalse(l1[i]); self.assertTrue(l1[i + 1]); self.assertTrue(l1[i + 14]); self.assertFalse(l1[i + 15])
        self.assertFalse(l2[cal < pd.Timestamp("2019-08-28")].any())
        self.assertTrue(l2[cal >= pd.Timestamp("2019-09-28")].all())   # falling series: new 120-day lows (from 2019-06-01 + 119)
        self.assertEqual((K.COSIGN_FNG_DAYS, K.COSIGN_FUND_LOW_DAYS, K.COSIGN_FUND_LOOKBACK, K.COSIGN_FNG_LAG), (14, 120, 14, 1))

    def test_deferred_first_tranche_once(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        i0 = cal.get_loc(pd.Timestamp("2019-03-01"))
        ero = np.zeros(len(cal), bool); ero[i0 - 5:i0 + 5] = True
        cs = np.zeros(len(cal), bool); cs[i0 + 20] = True
        V = fixed_voters(cal, bot_on=(("PS", i0, i0 + 60), ("W20", i0, i0 + 60)), ero=ero, cosign=cs)
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=0))], 0, i0 + 80)
        buys = [f for f in res.fills if f["side"] == "buy"]
        self.assertEqual(len(buys), 1)
        self.assertEqual(buys[0]["i"], i0 + 21)              # deferred until the co-sign close, filled next open

    def test_no_cosign_needed_outside_ero(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        i0 = cal.get_loc(pd.Timestamp("2019-03-01"))
        V = fixed_voters(cal, bot_on=(("PS", i0, i0 + 60), ("W20", i0, i0 + 60)))
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=0))], 0, i0 + 80)
        self.assertEqual([f["i"] for f in res.fills if f["side"] == "buy"][0], i0 + 1)


# ---------------------------------------------------------------- (n) as-of
class TestN_Asof(unittest.TestCase):
    def test_unverifiable(self):
        s = IO.asof_status(["2026-11-26", "2026-11-27", "2020-01-01"])
        self.assertEqual(list(s), ["UNVERIFIABLE", "VERIFIABLE", "UNVERIFIABLE"])


# ---------------------------------------------------------------- (p) E3 hourly only / (x) G-NOMIX
class TestPX_Nomix(unittest.TestCase):
    def test_mix_raises(self):
        d = pd.DataFrame({"close": [1.0]}); d.attrs["timeframe"] = "daily"
        h = pd.DataFrame({"close": [1.0]}); h.attrs["timeframe"] = "hourly"
        with self.assertRaises(IO.MixError):
            IO.nomix(d, h)
        with self.assertRaises(IO.MixError):
            VT.e3_premium(h, d, {})

    def test_e3_from_hourly_only(self):
        src = inspect.getsource(VT.e3_premium) + inspect.getsource(VT.e3_daily) + inspect.getsource(VT.e3_states)
        self.assertNotIn("candles", src); self.assertNotIn("load_candles", src)
        self.assertEqual(FIX["inp"]["e3"].attrs["timeframe"], "hourly")

    def test_daily_voters_refuse_hourly(self):
        h = FIX["inp"]["e3"].to_frame("close"); h.attrs["timeframe"] = "hourly"
        for fn in (VT.sma10_vote, VT.w20_vote):
            with self.assertRaises(Exception):
                fn(h.assign(volume=1.0), FIX["cal"])


# ---------------------------------------------------------------- (r) home rules / (aa) home bands
def ref_band(w0, w1, nT, kT, sT, h, ero, b=0.5):
    """Reference written from plan 5 text (independent of engine.home_rule)."""
    if w1 >= w0:
        return w0
    need = min(kT + h, sT)
    A = nT >= kT; Bk = nT >= need and A; C = Bk and ero
    ok = A if w1 >= b else (Bk if w1 > 0 else C)
    if ok:
        return w1
    if not A:
        return w0
    floor = 0.0 if C else (0.25 if Bk else b)
    return max(w1, min(w0, floor))


class TestR_AA_HomeRules(unittest.TestCase):
    def test_ladder_points(self):
        for h in (0, 1, 2):
            # to >= 50% needs nT >= kT
            self.assertEqual(EN.home_rule(1.0, 0.5, 2, 2, 5, h, False)[0], 0.5)
            self.assertEqual(EN.home_rule(1.0, 0.5, 1, 2, 5, h, False)[0], 1.0)
            # to 25% needs nT >= min(kT + h, |S|)
            need = min(2 + h, 5)
            self.assertEqual(EN.home_rule(0.5, 0.25, need, 2, 5, h, False)[0], 0.25)
            if need > 2:
                w1, clipped = EN.home_rule(0.5, 0.25, need - 1, 2, 5, h, False)
                self.assertEqual(w1, 0.5); self.assertTrue(clipped)
            # to 0 needs ERO and the (b) count, at every h
            self.assertEqual(EN.home_rule(0.25, 0.0, need, 2, 5, h, True)[0], 0.0)
            self.assertEqual(EN.home_rule(0.25, 0.0, need, 2, 5, h, False)[0], 0.25)
        # h = 0: the 25% rule equals the 50% rule
        self.assertEqual(EN.home_rule(0.5, 0.25, 2, 2, 5, 0, False)[0], 0.25)

    def test_arbitrary_weights(self):
        rng = np.random.default_rng(5)
        for _ in range(20000):
            w0 = float(rng.uniform(0, 1)); w1 = float(rng.choice([0.0, rng.uniform(0, w0)]))
            kT = int(rng.integers(1, 4)); sT = int(rng.choice([4, 5])); nT = int(rng.integers(0, sT + 1))
            h = int(rng.integers(0, 3)); ero = bool(rng.random() < 0.5)
            self.assertAlmostEqual(EN.home_rule(w0, w1, nT, kT, sT, h, ero)[0], ref_band(w0, w1, nT, kT, sT, h, ero), places=12)

    def test_blocked_step_retests(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        i0 = cal.get_loc(pd.Timestamp("2019-01-01"))
        V = fixed_voters(cal, top_on=(("TT", i0, i0 + 100), ("SMA10", i0, i0 + 100), ("E3", i0, i0 + 100), ("H26b", i0, i0 + 100), ("V5T", i0, i0 + 100)))
        ero = np.zeros(len(cal), bool); ero[i0 + 40:] = True
        V.ero = ero
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(top="Ta_k2", h=2))], 0, i0 + 100, start="btc")
        # m = 5, k = 2 -> 4 tranches owed: target 0; (c) blocked until ERO turns on, then the clipped step re-tests
        w = [x.get("BTC", 0) for x in res.weights]
        self.assertGreater(w[i0 + 39 - res.i0], 0.2)
        self.assertLess(w[-1], 0.01)


# ---------------------------------------------------------------- (s) reversion
class TestS_Reversion(unittest.TestCase):
    def test_idle(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        V = fixed_voters(cal)
        for h in (0, 1, 2):
            res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=h))], 0, 200)
            idle = [f for f in res.fills if f["tag"] == "idle"]
            if h == 0:
                self.assertEqual(idle, [])
            else:
                self.assertEqual([f["i"] for f in idle][:3], [30, 60, 90])   # quiet closes 0..29 -> order at close 29
                self.assertEqual(len(idle), 4)
        res = EN.Engine(mkt, V, assets=("BTC",)).run([(0, EN.Settings(h=1))], 0, 200)
        self.assertEqual(res.decisions[30]["idle"], 1)                      # counter reset after the fill


# ---------------------------------------------------------------- (t) ETH rules / (w) SOL rules
class TestTW_EthSol(unittest.TestCase):
    def test_ratio_window_and_eligibility(self):
        x = FIX["inp"]["candles"]["ETH"]; btc = FIX["inp"]["candles"]["BTC"]; cal = FIX["cal"]
        el, br, z = VT.ratio_state(x, btc, cal)
        xr = x[x["volume"] > 0]["close"]; R = (xr / btc["close"]).dropna()
        i = cal.get_loc(pd.Timestamp("2018-06-01"))
        Rw = R[R.index <= cal[i]].iloc[-200:]
        self.assertAlmostEqual(z[i], Rw.iloc[-1] / Rw.mean() - 1, places=12)
        first = np.argmax(el)
        self.assertEqual(int((x["volume"] > 0).loc[:cal[first]].sum()), 200)

    def test_destination_tiebreak(self):
        cal = FIX["cal"]
        n = len(cal)
        mk = lambda zv: (np.ones(n, bool), np.ones(n, bool), np.full(n, zv))
        V = fixed_voters(cal)
        for ze, zs, want in ((0.1, -0.1, ["ETH"]), (-0.1, 0.2, ["SOL"]), (0.1, 0.2, ["SOL"]), (0.3, 0.2, ["ETH"]),
                             (0.2, 0.2, ["ETH"]), (-0.1, -0.1, ["BTC"]), (0.0, 0.0, ["BTC"])):
            V.ratio = {"ETH": mk(ze), "SOL": mk(zs)}
            self.assertEqual(EN.destination(5, V, ("BTC", "ETH", "SOL")), want)
        V.ratio = {"ETH": mk(-0.1), "SOL": mk(0.2)}
        self.assertEqual(EN.destination(5, V, ("BTC", "ETH")), ["BTC"])

    def test_sell_order(self):
        cal = FIX["cal"]; n = len(cal)
        V = fixed_voters(cal)
        V.ratio = {"ETH": (np.ones(n, bool), np.ones(n, bool), np.full(n, 0.1)), "SOL": (np.ones(n, bool), np.ones(n, bool), np.full(n, 0.1))}
        self.assertEqual(EN.sell_order_assets(3, V, ["AAA"]), ["AAA", "SOL", "ETH"])
        V.ratio["SOL"] = (np.ones(n, bool), np.ones(n, bool), np.full(n, 0.5))
        self.assertEqual(EN.sell_order_assets(3, V, []), ["ETH", "SOL"])

    def test_sol_no_orders_before_2022_01_02(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        cut = cal.get_loc(pd.Timestamp("2022-01-02"))
        for seed in range(6):
            res = EN.Engine(mkt, rand_voters(cal, 300 + seed, p=0.3)).run([(0, EN.Settings())], 0, len(cal) - 1)
            for d in res.decisions:
                if d["i"] < cut:
                    self.assertFalse(any(o[0] == "SOL" for o in d["orders"]))
            self.assertTrue(all(f["i"] > cut for f in res.fills if f["asset"] == "SOL"))

    def test_rotation_two_orders(self):
        cal, mkt = FIX["cal"], FIX["mkt"]
        n = len(cal)
        V = fixed_voters(cal)
        z = np.full(n, 0.2); i0 = cal.get_loc(pd.Timestamp("2019-01-01")); z[i0 + 40:] = -0.1
        V.ratio = {"ETH": (np.ones(n, bool), np.ones(n, bool), z)}
        V.votes["PS"][i0:i0 + 3] = True; V.votes["W20"][i0:i0 + 3] = True
        res = EN.Engine(mkt, V, assets=("BTC", "ETH")).run([(0, EN.Settings(h=0))], 0, i0 + 60)
        rot = [f for f in res.fills if f["tag"] in ("rotation", "rotation_buy")]
        self.assertEqual([f["asset"] for f in rot], ["ETH", "BTC"])
        self.assertEqual(rot[0]["i"], i0 + 42)               # 2nd consecutive close with z <= 0 is i0+41 -> fill next open
        self.assertEqual(WF.events(res.fills, rot[0]["i"], rot[0]["i"]), 2)

    def test_grid_unchanged_by_sol(self):
        self.assertEqual(len(K.SEARCH_SPACE_21), 21); self.assertEqual(len(K.SEARCH_SPACE_25), 25)
        self.assertFalse(any("SOL" in s or "ETH" in s for s in K.SEARCH_SPACE_25))


# ---------------------------------------------------------------- (u) S-3 / (ab) pass-set books: no ledger rows
class TestUAB_NoLedgerRows(unittest.TestCase):
    def test_s3_subsets(self):
        s = EN.Settings(drop=("V5T", "V5B"))
        T, kT, B, kB = s.subsets()
        self.assertNotIn("V5T", T); self.assertNotIn("V5B", B)

    @unittest.skipUnless(_GOV_MANIFEST.exists(), _NO_MAN)
    def test_books_do_not_touch_ledger(self):
        import hashlib
        led = ROOT / "prereg-registry/TRIAL_LEDGER.jsonl"; man = ROOT / "prereg-registry/MANIFEST.jsonl"
        h0 = (hashlib.sha256(led.read_bytes()).hexdigest(), hashlib.sha256(man.read_bytes()).hexdigest())
        from guards import official_breakdown
        b0 = official_breakdown()
        cal, eng = FIX["cal"], EN.Engine(FIX["mkt"], FIX["V"])
        bl = WF.blocks(cal)[:3]
        ch = [(EN.Settings(), True)] * 3
        for e in (eng, EN.Engine(FIX["mkt"], FIX["V"], assets=("BTC",)), EN.Engine(FIX["mkt"], FIX["V"], cost=0.01)):
            WF.stitched(e, cal, bl, ch)
            WF.stitched(e, cal, bl, ch, drop=("V5T", "V5B"))
        self.assertEqual(official_breakdown(), b0)
        self.assertEqual(h0, (hashlib.sha256(led.read_bytes()).hexdigest(), hashlib.sha256(man.read_bytes()).hexdigest()))
        for f in ("engine.py", "walkforward.py", "runner.py", "peers.py"):
            src = (ROOT / "src/wf_v1" / f).read_text()
            self.assertNotIn("log_procedure", src); self.assertNotIn("log_considered", src)


# ---------------------------------------------------------------- (v) bootstrap call
class TestV_Bootstrap(unittest.TestCase):
    def test_kwargs(self):
        seen = {}
        def spy(a, **kw):
            seen.update(kw); return 0.5
        ST.boot_p(np.zeros(10), _fn=spy)
        self.assertEqual(seen, dict(draws=10000, block=30, seed=20261206))

    def test_default_is_wm_v15(self):
        from wm_v15.stats import one_sided_p
        a = np.random.default_rng(1).normal(0.001, 0.01, 300)
        self.assertEqual(ST.boot_p(a), one_sided_p(a, draws=10000, block=30, seed=20261206))


# ---------------------------------------------------------------- (y) spec hash from printed text
class TestY_SpecHash(unittest.TestCase):
    @unittest.skipUnless(_UPI_CANDLE.exists(), _NO_UPI)
    def test_rows(self):
        from guards.ledger import procedure_spec_hash
        rows = PT.printed_rows()
        self.assertEqual(len(rows), 5)
        for r, (tid, arm, lam, h) in zip(rows, K.PROCEDURES):
            spec = r["spec"]
            self.assertEqual(sorted(spec), ["block_length", "costs", "objective", "search_space", "start_date", "tie_break"])
            self.assertEqual(procedure_spec_hash(spec), r["spec_hash"])
            self.assertEqual(procedure_spec_hash(K.procedure_spec(arm, lam)), h)
            self.assertEqual(h, r["spec_hash"])
            self.assertEqual(len(spec["search_space"]), r["grid_size"])
            self.assertEqual(K.procedure_spec(arm, lam), spec)
        self.assertTrue(K.costs_string(25, "primary").endswith(" [PRIMARY]"))
        self.assertEqual(K.OBJECTIVE, rows[0]["spec"]["objective"]); self.assertEqual(K.TIE_BREAK, rows[0]["spec"]["tie_break"])
        self.assertEqual(len(K.considered_ids()), 51)


# ---------------------------------------------------------------- open placeholders / allow-list
class TestPins(unittest.TestCase):
    def test_no_open_placeholders(self):
        """Only the D-3 adapter pins (option A, awaiting the DE) may be open; CODE FROZEN refuses while any is open."""
        self.assertEqual(K.open_placeholders(), sorted(n for n, v in K.D3_PINS.items() if not v[1]))

    def test_ten_pins_match_de_manifests(self):
        got = IO.verify_pin_manifests(IO.Ctx())
        self.assertEqual(len([n for n in got if n != "usdt_gaps"]), 10)

    def test_allow_list_contents(self):
        al = IO.Ctx().allow_list()
        want = {"history/pins/walkforward_20261206/universe_asof_daily.csv.gz": "dd3411ae63a5c05e7e753d099c2f65d4f83407214406e2e1ba9ac80320de1d51",
                "history/pins/walkforward_20261206/universe_asof_intervals.csv": "1cfc2684bd595a7968f3a76601ea2c543b930b19b20d4bc3e44a7fb633acef3c",
                "history/pins/walkforward_20261206/stablecoin_total_supply.parquet": "d8b6e3a2a5da8944d19331eb4d37334206450dedc43c0044703596a4a019fb52"}
        for p, s in want.items():
            self.assertEqual(al[p], s)
        for sc in K.SIDECARS:
            self.assertIn(sc, al)
        self.assertFalse(any("a93af3a7" in s for s in al.values()))


# ---------------------------------------------------------------- (c) and (f): fixture logic only
class TestC_D3Fixture(unittest.TestCase):
    def test_recheck(self):
        idx = pd.date_range("2016-01-01", "2025-12-31", freq="D")
        data = {"x": pd.Series(np.arange(len(idx), dtype=float), index=idx)}
        fit = lambda d, y: [round(float(d["x"].iloc[-200:].mean()) % 7, 3)] * 10
        pinned = {y: fit({"x": data["x"][data["x"].index < pd.Timestamp(f"{y}-01-01")]}, y) for y in HD.D3_CUTS}
        self.assertTrue(all(HD.d3_recheck(fit, data, pinned).values()))
        leaky = lambda d, y: [round(float(data["x"].iloc[-1]), 3)] * 10 if y == 2023 else fit(d, y)
        self.assertFalse(HD.d3_recheck(leaky, data, pinned)[2023])
        with self.assertRaises(HD.HeldUntilSignoff):
            HD.d3_recheck_real(FIX["ctx"], None)
        rows = dict(IO.load_v5_schedule(FIX["ctx"]))
        r = HD.d3_recheck_real(FIX["ctx"], {"gate": {"x": 1}, "owner_ok": {"x": 1}},
                               fit_top10=lambda raw, y: rows[y], data={"px": {}}, cuts=tuple(rows))
        self.assertTrue(r["ok"])
        c = IO.Ctx(root=FIX["ctx"].root, pins=dict(FIX["ctx"].pins), sidecars=dict(FIX["ctx"].sidecars),
                   data_end=FIX["ctx"].data_end)
        rel, _s, tf = c.pins["d3_fred_dgs10"]
        c.pins["d3_fred_dgs10"] = (rel, None, tf)
        with self.assertRaises(HD.HeldUntilSignoff):                  # authorised but a D-3 pin is still open
            HD.d3_recheck_real(c, {"gate": {"x": 1}, "owner_ok": {"x": 1}})

    def test_pinned_schedule_rows(self):
        rows = dict(IO.load_v5_schedule(FIX["ctx"]))
        cuts = tuple(sorted(rows)[:1] + sorted(rows)[-1:])
        fit = lambda d, y: rows[y]
        r = HD.d3_recheck_pinned(FIX["ctx"], fit, {}, cuts)
        self.assertTrue(r["ok"])
        bad = lambda d, y: dict(rows[y], top_th=rows[y]["top_th"] + 0.01) if y == cuts[-1] else rows[y]
        self.assertFalse(HD.d3_recheck_pinned(FIX["ctx"], bad, {}, cuts)["ok"])


class TestF_E3RescoreFixture(unittest.TestCase):
    def test_lags_and_empirical(self):
        prem, cal = FIX["inp"]["e3"], FIX["cal"]
        res = HD.e3_votes_at_lags(VT.e3_daily, prem, cal, (66, 1.95))
        np.testing.assert_array_equal(res[66.0], FIX["V"].votes["E3"] | ~VT.availability(cal, "E3") & res[66.0])
        emp = HD.e3_votes_at_empirical_lag(prem, cal, np.full(len(cal), 66.0), VT.e3_states)
        np.testing.assert_array_equal(emp, VT.e3_daily(prem, cal, 65.5)[0])     # clipped to the empirical max 65.5 h
        with self.assertRaises(HD.HeldUntilSignoff):
            HD.e3_rescore_real(FIX["ctx"], None, cal)

    def test_rescore_on_fixture(self):
        cal = FIX["cal"]
        r = HD.e3_rescore(FIX["ctx"], cal)
        self.assertTrue(r["ok"]); self.assertEqual(set(r["vote_sha256"]), {"primary", "lag_1.95", "lag_65.5", "empirical"})
        HD.e3_rescore(FIX["ctx"], cal, expect_first_hour=r["first_usable_hour"])
        with self.assertRaises(RuntimeError):
            HD.e3_rescore(FIX["ctx"], cal, expect_first_hour="2019-05-31 15:00:00+00:00")

    def test_empirical_lag_by_day(self):
        cal = pd.date_range("2021-01-01", periods=3, freq="D")
        ts = pd.to_datetime(["2021-01-02 05:00", "2021-01-02 06:00"], utc=True)
        v = pd.DataFrame({"ts": ts, "available_at": ts + pd.Timedelta(hours=11), "vintage": ["live", "live"]})
        lag = HD.empirical_lag_by_day(v, cal)
        self.assertEqual(lag[0], 65.5); self.assertAlmostEqual(lag[1], 10.0); self.assertEqual(lag[2], 65.5)
        v2 = v.assign(vintage="backfill")
        self.assertTrue((HD.empirical_lag_by_day(v2, cal) == 65.5).all())


# ---------------------------------------------------------------- runner wiring
class TestRunner(unittest.TestCase):
    def test_owner_run_ok_record_form(self):
        """OWNER_RUN_OK (Auditor 8:09 PM ruling): after the SIGNOFF; quotes the owner's words verbatim with their source; cites
        the plan sha and the sha of the CODE_FROZEN line. Any missing or wrong field -> no owner OK."""
        import hashlib, json as _j
        from wf_v1 import runner as RN
        tmp = Path(tempfile.mkdtemp()) / "M.jsonl"
        P = K.PLAN_SHA
        cf = _j.dumps({"record_type": "CODE_FROZEN", "plan_sha256": P, "entry": "WF CODE FROZEN"})
        so = _j.dumps({"record_type": "AUDITOR_SIGNOFF", "scope": "FREEZE", "plan_sha256": P})
        cf_sha = hashlib.sha256(cf.encode()).hexdigest()
        good = {"record_type": "OWNER_RUN_OK", "plan_sha256": P, "code_frozen_line_sha256": cf_sha,
                "owner_words_verbatim": "fixture words", "owner_words_source": "fixture source"}

        def wr(*recs):
            tmp.write_text("\n".join([cf, so] + [_j.dumps(r) for r in recs]) + "\n")
            return RN._owner_ok(P, manifest=tmp)
        self.assertEqual(wr(good)["owner_words_verbatim"], "fixture words")
        for k in RN.OWNER_OK_FIELDS:
            self.assertIsNone(wr({**good, k: ""}), k)
        self.assertIsNone(wr({**good, "code_frozen_line_sha256": "0" * 64}))
        tmp.write_text("\n".join([cf, _j.dumps(good), so]) + "\n")            # before the sign-off: not accepted
        self.assertIsNone(RN._owner_ok(P, manifest=tmp))

    def test_gate_first_and_refusal(self):
        from wf_v1 import runner as R
        from guards import GateError
        src = inspect.getsource(R.run).split('"""')[-1] if '"""' in inspect.getsource(R.run) else inspect.getsource(R.run)
        body = [l.strip() for l in inspect.getsource(R.run).splitlines()[1:] if l.strip()]
        self.assertTrue(body[0].startswith("from guards import"))
        self.assertIn("run_gate)(\"walkforward\", prefix=K.MANIFEST_PREFIX)", body[1])
        with self.assertRaises(GateError):                     # no CODE FROZEN / signoff yet: the real gate refuses
            R.run(tempfile.mkdtemp() + "/out")

    @unittest.skipUnless(_GOV_MANIFEST.exists(), _NO_MAN)
    def test_held_first_steps_first_and_abort(self):
        from wf_v1 import runner as R
        calls = []
        gate = lambda *a, **k: {"ledger_tip_sha256": "t", "plan_sha256": K.PINS["plan"][1]}
        req = lambda spec, tip=None: calls.append("req")
        def first_ok(ctx, auth, cal):
            calls.append("first"); self.assertIn("gate", auth); return {"ac": {"ok": True}, "sha256": "abc"}
        def comp(ctx):
            calls.append("compute"); return {"x": {"y": 1}}
        d = tempfile.mkdtemp() + "/o"
        out = R.run(d, _gate=gate, _require=req, ctx=FIX["ctx"], _compute=comp, _first=first_ok)
        self.assertEqual(calls[-2:], ["first", "compute"])
        self.assertTrue(Path(d, "held_first_steps.json").is_file())
        self.assertTrue(any(s.endswith("held_first_steps.json") for s in out["sums"]))
        def first_bad(ctx, auth, cal):
            raise RuntimeError("(ac) failed")
        calls.clear()
        with self.assertRaises(RuntimeError):
            R.run(tempfile.mkdtemp() + "/o", _gate=gate, _require=req, ctx=FIX["ctx"], _compute=comp, _first=first_bad)
        self.assertNotIn("compute", calls)
        from unittest import mock                                      # Delta 5: do not depend on whether the REAL MANIFEST holds an OWNER_RUN_OK
        with mock.patch.object(R, "_owner_ok", lambda plan_sha, manifest=None: None):
            with self.assertRaises(HD.HeldUntilSignoff):               # no OWNER_RUN_OK: the real first steps refuse
                R.run(tempfile.mkdtemp() + "/o", _gate=gate, _require=req, ctx=FIX["ctx"], _compute=comp)
        src = inspect.getsource(R.run)
        self.assertLess(src.index("first_steps_real"), src.index("compute_all"))

    def test_preflight_checks_wm15(self):
        import hashlib as _h
        for f, s in K.WM15_FROZEN.items():
            self.assertEqual(_h.sha256((ROOT / f).read_bytes()).hexdigest(), s)
        self.assertIn("WM15_FROZEN", inspect.getsource(__import__("wf_v1.runner", fromlist=["x"]).preflight))

    def test_preflight_refuses_wrong_wm15_sha(self):
        """MUST B (Auditor memo 10f6bbbb): pointing K.WM15_FROZEN at a wrong sha must make preflight raise RunRefused."""
        from unittest import mock
        from wf_v1 import runner as R
        wrong = dict(K.WM15_FROZEN)
        k = next(iter(wrong))
        wrong[k] = "0" * 64
        with mock.patch.object(K, "WM15_FROZEN", wrong):
            with self.assertRaises(R.RunRefused) as cm:
                R.preflight(FIX["ctx"])
        self.assertIn(k, str(cm.exception))
        self.assertIn("sha drift", str(cm.exception))

    def test_outputs_exclusive_0444(self):
        from wf_v1 import runner as R
        d = tempfile.mkdtemp() + "/o"
        R.write_outputs(d, {"a": {"x": 1}})
        self.assertEqual(oct(Path(d, "a.json").stat().st_mode & 0o777), "0o444")
        with self.assertRaises(FileExistsError):
            R.write_outputs(d, {"a": {"x": 1}})

    def test_run_signature(self):
        from wf_v1 import runner as R
        for fn in (R.run, R.compute_all, EN.Engine.run):
            for p in inspect.signature(fn).parameters:
                self.assertFalse(any(w in p.lower() for w in ("balance", "position", "units", "nav", "hold")), p)


if __name__ == "__main__":
    unittest.main()
