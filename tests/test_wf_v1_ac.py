"""(ac) no portfolio input (plan v17 section 12, Auditor M15-3 / M16-1), on synthetic fixture repos only.
(1) file-open trace incl. import time vs the allow-list; (2) sys.modules exclusion; (3) universe only from the two
as-of pins; (4) sentinel: portfolio/ and unstake pin files absent vs garbage -> byte-identical output; (5) static
deny-list over src/wf_v1; (6) start state. The plan's (ac)(1) trace over the REAL loader path (load only) is held:
set WF_AC_REAL=1 to run it once that is authorised."""
import inspect
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import config as K, inputs as IO, engine as EN, walkforward as WF, voters as VT, held as HD  # noqa: E402

FORBIDDEN_MODULES = ("asset_blocks", "universe_tiers", "staking_tracker", "upside_orders", "decision_card",
                     "card_display", "monitor", "coinbase_sync")
DENY = ("portfolio", "holdings", "staking", "unbond", "unstake", "dry_powder", "OWNER_DECISIONS", "do_not_unstake")
CAL_END_SHORT = "2019-12-31"
_RUNS = {}


def exempt(p: str) -> bool:
    """Interpreter / library files (stdlib, site-packages, zoneinfo, /dev, /proc) are not repo inputs."""
    roots = {sys.prefix, sys.base_prefix, sysconfig.get_paths()["stdlib"], sysconfig.get_paths()["purelib"],
             sysconfig.get_paths()["platlib"], "/usr/share/zoneinfo", "/dev", "/proc", "/etc/localtime", "/usr/lib/python3"}
    import site
    roots |= set(site.getsitepackages()) | {site.getusersitepackages()}
    return any(p == r or p.startswith(r.rstrip("/") + "/") for r in roots if r)


def run_child(root: Path, ctx: IO.Ctx, tag: str):
    cfgp = Path(tempfile.mkdtemp()) / "cfg.json"
    outp = cfgp.parent / "out.json"
    cfgp.write_text(json.dumps(dict(src=str(ROOT / "src"), root=str(root), pins=ctx.pins, sidecars=ctx.sidecars,
                                    data_end=ctx.data_end, cal_start=S.CAL_START, cal_end=CAL_END_SHORT, out=str(outp))))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)
    r = subprocess.run([sys.executable, str(ROOT / "tests/wf_v1_trace_child.py"), str(cfgp)], capture_output=True, text=True,
                       env=env, cwd=str(root), timeout=900)
    if r.returncode != 0:
        raise AssertionError(f"child failed ({tag}): {r.stderr[-3000:]}")
    return json.loads(outp.read_text())


def fixture():
    if "fix" not in _RUNS:
        d = Path(tempfile.mkdtemp(prefix="wfv1_ac_"))
        ctx = S.build(d)
        _RUNS["fix"] = (d, ctx)
    return _RUNS["fix"]


class TestAC1_Trace(unittest.TestCase):
    def test_every_open_is_allowed(self):
        d, ctx = fixture()
        out = run_child(d, ctx, "trace")
        allow = set(out["allow"])
        src = str(ROOT / "src")
        bad = sorted({p for p in out["opened"] if not exempt(p) and p not in allow and not p.startswith(src + "/")})
        self.assertEqual(bad, [], f"paths outside the allow-list: {bad[:10]}")
        # src/ opens are only wf_v1 code or the three MANIFEST L41 wm_v15 files (MUST 3: not any path under src/)
        code_ok = {str(ROOT / f) for f in K.CODE_ALLOW_FILES}
        badsrc = [p for p in out["opened"] if p.startswith(src + "/")
                  and not (p.endswith(".py") and (p in code_ok or p.startswith(str(ROOT / "src/wf_v1") + "/")))]
        self.assertEqual(badsrc, [])
        opened_inputs = {p for p in out["opened"] if p in allow}
        self.assertIn(str(d / ctx.pins["universe_asof_daily"][0]), opened_inputs)
        self.assertIn(str(d / ctx.pins["e3_usdt_kraken_1h"][0]), opened_inputs)
        self.assertTrue(any(p.endswith(".sha256") for p in opened_inputs))
        _RUNS["trace"] = out

    def test_real_loader_path_load_only(self):
        """MUST 2: the real (ac) load-only trace is implemented (held.ac_trace) and tested here on the fixture only.
        Its real-history entry refuses without AUDITOR SIGNOFF scope=FREEZE and the owner's OK; it is not executed."""
        d, ctx = fixture()
        r = HD.ac_trace(ctx)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["bad_data"], []); self.assertEqual(r["bad_code"], []); self.assertEqual(r["bad_modules"], [])
        self.assertIn("wm_v15.stats", r["wm15_imported"])
        self.assertGreater(r["n_inputs"], 10)
        with self.assertRaises(HD.HeldUntilSignoff):
            HD.ac_trace_real(IO.Ctx(), None)
        with self.assertRaises(HD.HeldUntilSignoff):
            HD.first_steps_real(IO.Ctx(), {"gate": {"x": 1}}, None)
        # negative: with the wm_v15 files off the code allow-list the same trace fails (catches an unlisted import)
        from unittest import mock
        with mock.patch.object(K, "CODE_ALLOW_FILES", ()):
            r2 = HD.ac_trace(ctx)
        self.assertFalse(r2["ok"]); self.assertTrue(any(m.startswith("wm_v15") for m in r2["bad_modules"]))
        # negative: a pinned file whose bytes differ from the allow-list sha fails as bad_data
        p = d / ctx.pins["fear_greed"][0]
        orig = p.read_bytes()
        try:
            p.write_bytes(orig + b"\n")
            with self.assertRaises(Exception):
                HD.ac_trace(ctx)          # the loader's own sha check refuses inside the child
        finally:
            p.write_bytes(orig)

    def test_wm15_open_no_file(self):
        """MUST 3: importing wm_v15.stats (pulled by wf_v1.stats.boot_p) opens no data file."""
        code = ("import builtins,io,sys,json;O=[];_o=builtins.open\n"
                "def h(f,*a,**k):\n O.append(str(f)); return _o(f,*a,**k)\n"
                "builtins.open=h; io.open=h\n"
                f"sys.path.insert(0,{str(ROOT / 'src')!r})\n"
                "import wm_v15.stats as W; import numpy as np; W.one_sided_p(np.arange(50.0)-20, draws=50, block=5, seed=1)\n"
                "print(json.dumps(O))")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1"); env.pop("PYTHONPATH", None)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        opened = [p for p in json.loads(r.stdout.strip().splitlines()[-1]) if not exempt(p)]
        self.assertEqual(opened, [])


class TestAC2_Modules(unittest.TestCase):
    def test_sys_modules_exclusion(self):
        out = _RUNS.get("trace") or run_child(*fixture(), "mods")
        mods = set(out["modules"])
        hit = [m for m in mods for f in FORBIDDEN_MODULES if m == f or m.endswith("." + f) or m.startswith(f + ".")]
        self.assertEqual(hit, [])
        self.assertNotIn("edge_v1", mods); self.assertNotIn("forward_holdout", mods)
        self.assertIn("wf_v1.pure_blocks", mods)


class TestAC3_Universe(unittest.TestCase):
    def test_universe_only_from_asof_pins(self):
        d, ctx = fixture()
        c = IO.Ctx(root=ctx.root, pins=ctx.pins, sidecars=ctx.sidecars, data_end=ctx.data_end)
        IO.load_universe_asof(c)
        rels = {r for r, _ in c.reads}
        want = {ctx.pins["universe_asof_daily"][0], ctx.pins["universe_asof_intervals"][0]}
        self.assertEqual({r for r in rels if not r.endswith(".sha256")}, want)
        real = IO.Ctx().allow_list()
        self.assertEqual(real["history/pins/walkforward_20261206/universe_asof_daily.csv.gz"], "dd3411ae63a5c05e7e753d099c2f65d4f83407214406e2e1ba9ac80320de1d51")
        self.assertEqual(real["history/pins/walkforward_20261206/universe_asof_intervals.csv"], "1cfc2684bd595a7968f3a76601ea2c543b930b19b20d4bc3e44a7fb633acef3c")
        self.assertFalse(any("universe.csv" in p and "asof" not in p for p in real))
        for f in (ROOT / "src/wf_v1").glob("*.py"):
            t = f.read_text()
            for w in ("actionable_set", "load_tiers", "holdings_assets", "load_holdings", "hourly/universe"):
                self.assertNotIn(w, t, f.name)


class TestAC4_Sentinel(unittest.TestCase):
    def test_absent_vs_garbage_byte_identical(self):
        d, ctx = fixture()
        a = Path(tempfile.mkdtemp(prefix="wfv1_sentA_")) / "repo"; b = Path(tempfile.mkdtemp(prefix="wfv1_sentB_")) / "repo"
        shutil.copytree(d, a); shutil.copytree(d, b)
        # B: sentinel garbage where the live system keeps its own book and the unstake pins
        rng = np.random.default_rng(1)
        gar = lambda n: bytes(rng.integers(0, 256, n, dtype=np.uint8))
        (b / "portfolio").mkdir()
        for name in ("holdings.json", "dry_powder_state.json", "OWNER_DECISIONS.md", "staking.json", "orders.csv"):
            (b / "portfolio" / name).write_bytes(gar(4096))
        pd_ = b / K.PIN_DIR
        for name in ("eth_unstake_timing_daily.csv", "eth_unstake_effective_L_daily.csv", "UNSTAKE_TIMING_README.md", "unstake_timing_gaps.csv"):
            (pd_ / name).write_bytes(gar(2048))
        self.assertFalse((a / "portfolio").exists())
        ra = run_child(a, ctx, "sentA"); rb = run_child(b, ctx, "sentB")
        for k in ("nav", "nav2", "nav_bl"):
            self.assertEqual(json.dumps(ra[k]).encode(), json.dumps(rb[k]).encode(), k)
        self.assertFalse(any("/portfolio" in p or "unstake" in p.lower() for p in rb["opened"]))


class TestAC5_DenyList(unittest.TestCase):
    def test_static(self):
        hits = []
        for f in sorted((ROOT / "src/wf_v1").rglob("*")):
            if f.is_file():
                t = f.read_bytes().decode("latin-1")
                for w in DENY:
                    if w in t:
                        hits.append((str(f.relative_to(ROOT)), w))
        self.assertEqual(hits, [])


class TestAC6_StartState(unittest.TestCase):
    def test_no_balance_param_and_start(self):
        for fn in (EN.Engine.run, WF.stitched, WF.walk_forward, WF.select_block):
            for p in inspect.signature(fn).parameters:
                self.assertFalse(any(w in p.lower() for w in ("balance", "position", "units", "nav", "hold", "cash")), (fn.__name__, p))
        d, ctx = fixture()
        inp = VT.load_inputs(ctx); cal = pd.date_range(S.CAL_START, CAL_END_SHORT, freq="D")
        V = VT.compute(inp, cal)
        mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
        eng = EN.Engine(mkt, V)
        bl = WF.blocks(cal); ch = [(EN.Settings(), True)] * len(bl)
        cap = {}
        orig = EN.Engine._fill
        def spy(self, bk, i, fills, fill_at):
            cap.setdefault("first", (bk.cash, dict(bk.units))); return orig(self, bk, i, fills, fill_at)
        EN.Engine._fill = spy
        try:
            r = WF.stitched(eng, cal, bl, ch)
        finally:
            EN.Engine._fill = orig
        self.assertEqual(r.i0, 0)
        self.assertEqual(cap["first"][0], 10000.0); self.assertTrue(all(v == 0.0 for v in cap["first"][1].values()))
        self.assertEqual(K.START_NAV, 10000.0)
        r1 = WF.stitched(eng, cal, bl, ch, start="btc")
        self.assertEqual(r1.i0, 0); self.assertAlmostEqual(r1.weights[0]["BTC"], 1.0, places=12)
        r2 = WF.stitched(eng, cal, bl, ch, start="btc_oos")
        self.assertEqual(cal[r2.i0], pd.Timestamp("2018-04-01")); self.assertAlmostEqual(r2.weights[0]["BTC"], 1.0, places=12)
        self.assertEqual(cal[0], pd.Timestamp(S.CAL_START))


if __name__ == "__main__":
    unittest.main()
