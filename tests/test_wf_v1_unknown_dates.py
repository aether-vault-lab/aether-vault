"""Delta 5 (Auditor ruling 2026-12-07 after the 8:04 AM abort): UNKNOWN / unparseable dates in the as-of intervals pin.
Real-pin tests only READ and PARSE pin rows (no (ac) trace, no D-3 refit, no (f), no walk-forward). The fixture tests use
synthetic data. Letters: U1-U5 real pins, U6-U12 fixture variants, U13 static parse-site check, U14 run record."""
import copy
import csv
import gzip
import hashlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_UPI_CANDLE = ROOT / "history/snapshots/cs_v02_frozen/universe/cb_UPI.csv"
_NO_UPI = "pinned UPI candle file (public Coinbase market data) is not bundled in the public copy"
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import config as K, inputs as IO, d3_pure as D3, held as HD  # noqa: E402

BASE = {}


def setUpModule():
    d = Path(tempfile.mkdtemp(prefix="wfv1_unk_"))
    BASE.update(root=d / "base", ctx=S.build(d / "base"))


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _repin(ctx, name, b: bytes, sidecar=True):
    rel, _s, tf = ctx.pins[name]
    (ctx.root / rel).write_bytes(b)
    ctx.pins[name] = (rel, _sha(b), tf)
    sc = rel + ".sha256"
    if sc in ctx.sidecars or sidecar and (ctx.root / sc).exists():
        sb = f"{_sha(b)}  {Path(rel).name}\n".encode()
        (ctx.root / sc).write_bytes(sb); ctx.sidecars[sc] = _sha(sb)


def fresh(kind="zero_unknown", in_membership=True, listing="UNKNOWN", delist="UNKNOWN", int_days=0, man_days=0, bad_other=None):
    """A copy of the fixture with one extra ticker ZZZ (the UPI analogue) and the extra columns of the real intervals pin.
    kind 'zero_unknown': ZZZ has zero real candles; kind 'real': ZZZ has real candles (volume > 0 from 2018-01-01).
    bad_other = (ticker, column, value) overwrites one cell of an ordinary ticker's interval row."""
    d = Path(tempfile.mkdtemp(prefix="wfv1_unk_v_")) / "r"
    shutil.copytree(BASE["root"], d)
    b = BASE["ctx"]
    ctx = IO.Ctx(root=d, pins=copy.deepcopy(b.pins), sidecars=dict(b.sidecars), data_end=b.data_end)
    cal = S.fixture_cal()
    vol = np.zeros(len(cal)) if kind == "zero_unknown" else np.where(cal >= pd.Timestamp("2018-01-01"), 500.0, 0.0)
    rel = f"{K.CANDLE_DIR}/cb_ZZZ.csv"
    txt = "date,open,high,low,close,volume\n" + "\n".join(f"{x:%Y-%m-%d},1.0,1.0,1.0,1.0,{float(v)!r}" for x, v in zip(cal, vol))
    cb = (txt + "\n").encode(); (d / rel).write_bytes(cb)
    canon = _sha("\n".join(l for l in txt.splitlines()[1:] if l[:10] <= S.FIX_END).encode())
    # candle manifest with real_candle_days for every ticker
    M = pd.read_csv(d / ctx.pins["candle_manifest"][0], dtype=str, keep_default_na=False)
    real = {}
    for _, r in M.iterrows():
        rows = list(csv.reader(io.StringIO((d / r["pin_file"]).read_text())))[1:]
        real[r["ticker"]] = sum(1 for x in rows if x and x[0] <= S.FIX_END and float(x[5]) > 0)
    M["real_candle_days_thru_20261128"] = [str(real[t]) for t in M["ticker"]]
    M = pd.concat([M, pd.DataFrame([dict(ticker="ZZZ", pin_file=rel, pin_file_sha256=_sha(cb), canon_sha256_thru_20261128=canon,
                                         real_candle_days_thru_20261128=str(man_days))])], ignore_index=True)
    _repin(ctx, "candle_manifest", M.to_csv(index=False).encode())
    # intervals with the extra date columns of the real pin
    I = pd.read_csv(d / ctx.pins["universe_asof_intervals"][0], dtype=str, keep_default_na=False)
    I["real_candle_days_thru_20261128"] = [str(real[t]) for t in I["ticker"]]
    I["status_2026_11_29"] = "online"; I["last_real_candle_thru_20261128"] = "2025-06-30"
    I["listing_announcement_date"] = "UNKNOWN"; I["delist_announcement_date"] = "NA"; I["successor_effective_date"] = ""
    I = pd.concat([I, pd.DataFrame([dict(ticker="ZZZ", listing_date=listing, delist_last_real_candle_date=delist,
                                         real_candle_days_thru_20261128=str(int_days), status_2026_11_29="delisted",
                                         last_real_candle_thru_20261128="UNKNOWN" if kind == "zero_unknown" else "2025-06-30",
                                         listing_announcement_date="UNKNOWN", delist_announcement_date="UNKNOWN", successor_effective_date="")])], ignore_index=True)
    if bad_other:
        t, c, v = bad_other
        I.loc[I["ticker"] == t, c] = v
    _repin(ctx, "universe_asof_intervals", I.to_csv(index=False).encode())
    # daily membership: ZZZ listed as a member on some days (the 'missing' check must not drop it silently)
    U = pd.read_csv(io.BytesIO(gzip.decompress((d / ctx.pins["universe_asof_daily"][0]).read_bytes())), dtype=str, keep_default_na=False)
    if in_membership:
        U.loc[U.index[1000:1010], "members_eligible_200"] = U.loc[U.index[1000:1010], "members_eligible_200"] + " ZZZ"
    _repin(ctx, "universe_asof_daily", gzip.compress(U.to_csv(index=False).encode(), mtime=0))
    # D-3 input manifest: add the ZZZ candle file (the exclusion rule reads it)
    DM = pd.read_csv(d / ctx.pins["d3_input_manifest"][0], dtype=str, keep_default_na=False)
    DM = pd.concat([DM, pd.DataFrame([dict(path=rel, sha256=_sha(cb))])], ignore_index=True)
    _repin(ctx, "d3_input_manifest", DM.to_csv(index=False).encode(), sidecar=False)
    return ctx


# ------------------------------------------------------------------ U1-U5: the real pins (read and parse only)
@unittest.skipUnless(_UPI_CANDLE.exists(), _NO_UPI)
class TestRealPins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = IO.Ctx()

    def test_u1_upi_is_the_only_unknown_listing_and_has_no_real_candles_in_the_pinned_file(self):
        I = pd.read_csv(io.BytesIO(IO.read_pinned(self.ctx, "universe_asof_intervals")), dtype=str, keep_default_na=False)
        self.assertEqual(I[I["listing_date"].str.upper() == "UNKNOWN"]["ticker"].tolist(), ["UPI"])
        m = self.ctx.candle_manifest()["UPI"]
        b = IO._read(self.ctx, m["pin_file"], m["pin_file_sha256"])                  # the pinned candle FILE, not the CSV count
        rows = [x for x in csv.reader(io.StringIO(b.decode()))][1:]
        self.assertEqual(len(rows), 300)
        self.assertEqual(sum(1 for x in rows if float(x[5]) > 0), 0)
        self.assertEqual(IO.candle_real_days(self.ctx, "UPI"), 0)

    def test_u2_upi_row_is_excluded_with_evidence(self):
        ex = IO.excluded_tickers(IO.Ctx())
        self.assertEqual(sorted(ex), ["UPI"])
        e = ex["UPI"]
        self.assertEqual((e["listing_date"], e["intervals_real_candle_days"], e["manifest_real_candle_days"], e["candle_file_real_days"]),
                         ("UNKNOWN", 0, 0, 0))
        self.assertEqual(e["candle_file_sha256"], "4748d635cff2e01814e04720fac63ce6c08851ef471f98f42093572026ae0f77")

    def test_u3_real_upi_pin_row_passes_every_loader_it_used_to_crash(self):
        ctx = IO.Ctx()
        u = D3.universe_from_asof(ctx)             # the 8:04 AM abort: pd.Timestamp('UNKNOWN') in d3_pure.universe_from_asof
        self.assertNotIn("UPI", u)
        self.assertEqual(len(u), 476)
        mem, I = IO.load_universe_asof(ctx)
        self.assertNotIn("UPI", set(I["ticker"].astype(str)))
        self.assertTrue(all("UPI" not in s for s in mem.values()))
        self.assertEqual(ctx._excluded["UPI"]["asof_daily_member_days_removed"], 0)
        self.assertNotIn("UPI", IO.candle_tickers(ctx))
        with self.assertRaises(IO.PinError):
            IO.load_candles(ctx, "UPI")

    def test_u4_d3_input_manifest_covers_every_read_including_the_upi_candle_file(self):
        ctx = IO.Ctx(); D3.universe_from_asof(ctx)
        self.assertIn(self.ctx.candle_manifest()["UPI"]["pin_file"], {p for p, _s in ctx.reads})
        D3.check_manifest(ctx, ctx.reads)

    def test_u5_every_date_column_of_the_real_intervals_pin_has_defined_handling(self):
        ctx = IO.Ctx(); mem, I = IO.load_universe_asof(ctx)
        d = IO.interval_dates(I)
        self.assertEqual(len(d), 477)
        self.assertEqual(sum(1 for _t, (lo, hi) in d.items() if hi is not None), 85)       # 85 ISO delist dates, 392 blank/NA (scan)
        # the Auditor's UNKNOWN counts in the raw pin
        R = pd.read_csv(io.BytesIO(IO.read_pinned(ctx, "universe_asof_intervals")), dtype=str, keep_default_na=False)
        cnt = {c: int((R[c].str.upper() == "UNKNOWN").sum()) for c in R.columns if (R[c].str.upper() == "UNKNOWN").any()}
        self.assertEqual({k: cnt[k] for k in ("listing_date", "delist_last_real_candle_date", "last_real_candle_thru_20261128",
                                              "delist_announcement_date", "listing_announcement_date")},
                         {"listing_date": 1, "delist_last_real_candle_date": 1, "last_real_candle_thru_20261128": 1,
                          "delist_announcement_date": 86, "listing_announcement_date": 478})


# ------------------------------------------------------------------ U6-U12: fixture variants
class TestExclusionFixture(unittest.TestCase):
    def test_u6_zero_candle_unknown_ticker_is_excluded_everywhere_and_recorded(self):
        ctx = fresh("zero_unknown", in_membership=True)
        ex = IO.excluded_tickers(ctx)
        self.assertEqual(list(ex), ["ZZZ"])
        mem, I = IO.load_universe_asof(ctx)
        self.assertTrue(all("ZZZ" not in s for s in mem.values()))
        self.assertNotIn("ZZZ", set(I["ticker"]))
        self.assertEqual(ctx._excluded["ZZZ"]["asof_daily_member_days_removed"], 10)        # documented, never a silent drop
        u = D3.universe_from_asof(ctx)                                                       # no 'missing members' PinError
        self.assertNotIn("ZZZ", u)
        self.assertEqual(set(u), {"AAA", "BBB", "DDD", "ETH", "SOL"})
        self.assertNotIn("ZZZ", IO.candle_tickers(ctx))
        raw = D3.load_raw_pinned(ctx)                                                        # D-3 inputs unchanged by the exclusion
        self.assertEqual(set(raw["px"]), {"BTC", "AAA", "BBB", "DDD", "ETH", "SOL"})

    def test_u7_engine_secondary_and_b_ledger_membership_exclude_it(self):
        from wf_v1 import engine as EN, voters as VT, runner as RN
        from wf_v1.secondary import Secondary
        ctx = fresh("zero_unknown", in_membership=True)
        mem, iv = IO.load_universe_asof(ctx)
        alts = sorted({a for s in mem.values() for a in s} & set(IO.candle_tickers(ctx)))   # exactly runner.compute_all's derivation
        self.assertNotIn("ZZZ", alts)
        cal = S.fixture_cal()
        cand = {a: IO.load_candles(ctx, a) for a in set(alts) | {"BTC", "ETH", "SOL"}}
        inp = VT.load_inputs(ctx)
        mk2 = EN.Market.build(cal, cand, inp["dtb3"])
        sec = Secondary(cal, cand, {d: s - {"BTC", "ETH", "SOL"} for d, s in mem.items()}, mk2.dv30, iv)
        self.assertNotIn("ZZZ", sec.alts); self.assertNotIn("ZZZ", sec.delist_idx)
        src = Path(RN.__file__).read_text()
        self.assertIn("IO.load_universe_asof(ctx)", src); self.assertIn("IO.candle_tickers(ctx)", src)   # runner derives alts from the filtered loaders

    def test_u8_unknown_listing_with_real_candles_raises_pinerror(self):
        ctx = fresh("real", in_membership=False, int_days=0, man_days=0)
        with self.assertRaises(IO.PinError) as c:
            IO.excluded_tickers(ctx)
        self.assertIn("real candles", str(c.exception))

    def test_u9_zero_count_in_csv_is_not_enough_the_pinned_file_decides(self):
        # intervals and manifest both say 0, but the pinned candle file has real candles: PinError, never an exclusion
        ctx = fresh("real", in_membership=False, int_days=0, man_days=0)
        self.assertGreater(IO.candle_real_days(ctx, "ZZZ"), 0)
        with self.assertRaises(IO.PinError):
            IO.load_universe_asof(ctx)
        with self.assertRaises(IO.PinError):
            D3.universe_from_asof(ctx)

    def test_u9b_counts_that_disagree_with_the_file_raise(self):
        ctx = fresh("zero_unknown", in_membership=False, int_days=5, man_days=0)             # intervals say 5, file says 0
        with self.assertRaises(IO.PinError):
            IO.excluded_tickers(ctx)
        ctx = fresh("zero_unknown", in_membership=False, int_days=0, man_days=7)
        with self.assertRaises(IO.PinError):
            IO.excluded_tickers(ctx)

    def test_u10_unparseable_listing_date_with_real_candles_raises_pinerror(self):
        for bad in ("soon", "2017-13-45", "2017/01/01", "UNKNOWN"):
            ctx = fresh("real", in_membership=False, listing=bad if bad != "UNKNOWN" else "2018-01-01", delist="NA",
                        bad_other=("AAA", "listing_date", bad))
            with self.subTest(bad=bad):
                if bad == "UNKNOWN":                                                          # UNKNOWN on a ticker with real candles
                    with self.assertRaises(IO.PinError):
                        IO.excluded_tickers(ctx)
                else:
                    with self.assertRaises(IO.PinError):
                        IO.load_universe_asof(ctx)
                    with self.assertRaises(IO.PinError):
                        D3.universe_from_asof(ctx)

    def test_u11_unknown_or_junk_delist_date_with_real_candles_raises_in_d3_and_secondary(self):
        from wf_v1.secondary import Secondary
        for bad in ("UNKNOWN", "someday", "2021-02-30"):
            ctx = fresh("zero_unknown", in_membership=False, bad_other=("DDD", "delist_last_real_candle_date", bad))
            with self.subTest(bad=bad):
                with self.assertRaises(IO.PinError):
                    D3.universe_from_asof(ctx)
                iv = pd.read_csv(ctx.root / ctx.pins["universe_asof_intervals"][0], dtype=str, keep_default_na=False)
                iv = iv[iv["ticker"] != "ZZZ"]
                cal = S.fixture_cal()
                cand = {"BTC": IO.load_candles(ctx, "BTC")}
                with self.assertRaises(IO.PinError):
                    Secondary(cal, cand, {}, {}, iv)

    def test_u11b_blank_and_na_delist_mean_not_delisted(self):
        ctx = fresh("zero_unknown", in_membership=False, bad_other=("DDD", "delist_last_real_candle_date", ""))
        _m, I = IO.load_universe_asof(ctx)
        self.assertIsNone(IO.interval_dates(I)["DDD"][1]); self.assertIsNone(IO.interval_dates(I)["AAA"][1])

    def test_u12_strict_unparsed_columns_and_unknown_ok_columns(self):
        ctx = fresh("zero_unknown", in_membership=False, bad_other=("AAA", "last_real_candle_thru_20261128", "UNKNOWN"))
        with self.assertRaises(IO.PinError):
            IO.load_universe_asof(ctx)                                                       # UNKNOWN on a ticker with real candles
        ctx = fresh("zero_unknown", in_membership=False, bad_other=("AAA", "listing_announcement_date", "garbage"))
        with self.assertRaises(IO.PinError):
            IO.load_universe_asof(ctx)
        ctx = fresh("zero_unknown", in_membership=False)                                     # UNKNOWN announcement dates are fine
        IO.load_universe_asof(ctx)


# ------------------------------------------------------------------ U13: every parse site of the interval date columns
class TestParseSites(unittest.TestCase):
    def test_u13_no_wf_v1_d3v5_or_guards_path_parses_an_interval_date_column_outside_inputs(self):
        cols = ("listing_date", "delist_last_real_candle_date", "last_real_candle_thru_20261128", "delist_announcement_date",
                "listing_announcement_date", "successor_effective_date")
        hits = {}
        for f in sorted((ROOT / "src").rglob("*.py")):
            rel = str(f.relative_to(ROOT))
            if not (rel.startswith(("src/wf_v1/", "src/guards/"))) or rel in ("src/wf_v1/inputs.py", "src/wf_v1/plan_text.py", "src/wf_v1/config.py"):
                continue
            for n, line in enumerate(f.read_text().splitlines(), 1):
                code = line.split("#")[0]
                if any(c in code for c in cols) and re.search(r"Timestamp|to_datetime|strptime|fromisoformat|parse_dates", code):
                    hits[f"{rel}:{n}"] = line.strip()
        self.assertEqual(hits, {}, f"unguarded date parse of an interval column: {hits}")
        for rel, needle in (("src/wf_v1/d3_pure.py", "IO.interval_dates(I)"), ("src/wf_v1/secondary.py", "interval_dates(intervals)")):
            self.assertIn(needle, (ROOT / rel).read_text())
        self.assertNotIn('errors="coerce"', (ROOT / "src/wf_v1/secondary.py").read_text())


# ------------------------------------------------------------------ U14: the run record lists the exclusion
class TestRunRecord(unittest.TestCase):
    def test_u14_first_steps_record_lists_excluded_tickers(self):
        ctx = fresh("zero_unknown", in_membership=True)
        orig = (HD.ac_trace_real, HD.d3_recheck_real, HD.e3_rescore_real, HD.require_authorised)
        try:
            HD.require_authorised = lambda a: None
            HD.ac_trace_real = lambda c, a: {"ok": True}
            HD.d3_recheck_real = lambda c, a, f=None, d=None: {"ok": True}
            HD.e3_rescore_real = lambda c, a, cal: {"stub": 1}
            out = HD.first_steps_real(ctx, {"gate": {}}, None)
        finally:
            HD.ac_trace_real, HD.d3_recheck_real, HD.e3_rescore_real, HD.require_authorised = orig
        self.assertEqual(list(out["excluded_tickers"]), ["ZZZ"])
        self.assertEqual(out["excluded_tickers"]["ZZZ"]["asof_daily_member_days_removed"], 10)
        self.assertEqual(out["excluded_tickers"]["ZZZ"]["candle_file_real_days"], 0)
        body = {k: v for k, v in out.items() if k != "sha256"}
        import json
        self.assertEqual(out["sha256"], hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest())

    @unittest.skipUnless(_UPI_CANDLE.exists(), _NO_UPI)
    def test_u14b_real_ctx_record_lists_upi(self):
        orig = (HD.ac_trace_real, HD.d3_recheck_real, HD.e3_rescore_real, HD.require_authorised)
        try:
            HD.require_authorised = lambda a: None
            HD.ac_trace_real = lambda c, a: {"ok": True}; HD.d3_recheck_real = lambda c, a, f=None, d=None: {"ok": True}
            HD.e3_rescore_real = lambda c, a, cal: {"stub": 1}                                # stubs: nothing runs on real history
            out = HD.first_steps_real(IO.Ctx(), {"gate": {}}, None)
        finally:
            HD.ac_trace_real, HD.d3_recheck_real, HD.e3_rescore_real, HD.require_authorised = orig
        self.assertEqual(list(out["excluded_tickers"]), ["UPI"])


if __name__ == "__main__":
    unittest.main()
