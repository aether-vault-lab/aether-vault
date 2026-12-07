"""D-3 adapter, option A (Auditor ruling 2026-12-06 8:09 PM CT): tests for conditions (b), (c), (e) and the placeholder
refusal of (a). Synthetic fixtures only; no real history is read by any test here."""
import ast
import os
import pickle
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wf_v1_synth as S  # noqa: E402
from wf_v1 import config as K, inputs as IO, held as HD, d3_pure as D3  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
_UPI_CANDLE = REPO / "history/snapshots/cs_v02_frozen/universe/cb_UPI.csv"
_ORIG_PLAN = REPO / "research/WALKFORWARD_FULLHISTORY_PREREG_DRAFT_2026-12-06.md"
_NO_REAL = ("needs pinned real-data inputs that are not bundled in the public copy: the UPI candle file "
           "(public Coinbase market data) and the byte-identical pinned pre-registration plan (the public plan is redacted)")
SRC = REPO / "src"
_CTX = None


def ctx():
    global _CTX
    if _CTX is None:
        _CTX = S.build(Path(tempfile.mkdtemp(prefix="wf_d3_fix_")))
    return IO.Ctx(root=_CTX.root, pins=dict(_CTX.pins), sidecars=dict(_CTX.sidecars), data_end=_CTX.data_end)


def _repo_modules():
    """Top-level names importable from src/ (packages and modules)."""
    return {p.stem for p in SRC.glob("*.py")} | {p.name for p in SRC.iterdir() if p.is_dir() and (p / "__init__.py").exists()}


def _imports(path: Path, pkg: str):
    """(absolute top-level names, resolved relative wf_v1 module paths) of every import statement, any depth."""
    tree = ast.parse(path.read_text())
    absn, rel = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            absn |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                absn.add(node.module.split(".")[0])
                if node.module.startswith("wm_v15"):
                    absn.add(node.module)
            else:
                base = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                mod = ".".join(base + ([node.module] if node.module else []))
                if node.module:
                    rel.add(mod)
                for a in node.names:
                    rel.add(f"{mod}.{a.name}")
    return absn, rel


def _modfile(mod):
    p = SRC / Path(*mod.split("."))
    if (p.with_suffix(".py")).exists():
        return p.with_suffix(".py")
    if (p / "__init__.py").exists():
        return p / "__init__.py"
    return None


class TestB_StaticNoImport(unittest.TestCase):
    def test_adapter_imports_nothing_outside_wf_v1(self):
        """(b): the transitive import closure of wf_v1.d3_pure and wf_v1.d3v5.* (module- and function-level imports)
        touches no src/ module except wf_v1 and the three L41 wm_v15 files."""
        repo = _repo_modules()
        todo = ["wf_v1.d3_pure"] + [f"wf_v1.d3v5.{p.stem}" for p in sorted((SRC / "wf_v1/d3v5").glob("*.py"))]
        seen, bad = set(), []
        allowed_wm = {f[len("src/"):-3].replace("/", ".") for f in K.WM15_FROZEN} | {"wm_v15"}
        while todo:
            m = todo.pop()
            if m in seen:
                continue
            seen.add(m)
            f = _modfile(m)
            if f is None:
                continue
            pkg = m if f.name == "__init__.py" else m.rsplit(".", 1)[0]
            absn, rel = _imports(f, pkg)
            for a in absn:
                top = a.split(".")[0]
                if top == "wf_v1":
                    todo.append(a)
                elif top == "wm_v15":
                    if a not in allowed_wm and a != "wm_v15":
                        bad.append((m, a))
                elif top in repo:
                    bad.append((m, a))
            todo += [r for r in rel if r.startswith("wf_v1")]
        self.assertEqual(bad, [], bad)
        self.assertIn("wf_v1.d3v5.engine", seen)

    def test_copies_carry_provenance_and_no_file_io(self):
        for p in sorted((SRC / "wf_v1/d3v5").glob("*.py")):
            t = p.read_text()
            if p.name != "__init__.py":
                self.assertIn("# PROVENANCE source src/", t, p)
            for bad in ("read_csv", "open(", "read_text", "read_bytes", "HIST", "RESULTS", "to_csv", "savefig"):
                self.assertNotIn(bad, t, (p.name, bad))

    def test_copies_match_live_code_modulo_rewrites(self):
        """The copies differ from the live modules only by the generator's import / deny-word rewrites."""
        sys.path.insert(0, "internal/cs_build_notes/wf/v17_code")
        gen = Path("internal/cs_build_notes/wf/v17_code/gen_d3v5_copies.py")
        if not gen.exists():
            self.skipTest("generator not on this box")
        import importlib.util
        spec = importlib.util.spec_from_file_location("_gen_probe", gen)
        src = gen.read_text()
        fix_src = src[src.index("DENY_REWRITE"):src.index("def header")]
        ns = {"re": __import__("re")}
        exec(fix_src, ns)
        for m in ("engine.py", "strategy.py", "strategy_v5.py", "cycle.py", "features.py"):
            body = (SRC / "wf_v1/d3v5" / m).read_text().split("\n", 2)[2]
            self.assertEqual(body, ns["fix"]((SRC / m).read_text()), m)


class TestB_OpenTraceDuringD3(unittest.TestCase):
    def test_pinned_loads_pass(self):
        c = ctx()
        with D3.refuse_unpinned(c) as refused:
            raw = D3.load_raw_pinned(c)
        self.assertEqual(refused, [])
        self.assertEqual(sorted(raw["px"]), ["AAA", "BBB", "BTC", "DDD", "ETH", "SOL"])
        self.assertTrue((raw["px"]["DDD"].index <= pd.Timestamp("2021-01-15")).all())   # as-of interval end

    def test_unpinned_data_path_refused(self):
        c = ctx()
        stray = Path(c.root) / "history/universe/cb_AAA.csv"          # the live universe dir: never a D-3 input
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_text("date,open\n")
        with self.assertRaises(IO.PinError):
            D3.run_d3(c, cuts=(2019,), fit=lambda raw, y: open(stray).read())

    def test_live_refit_extra_paths_refused(self):
        """(ac)/(b): the live run_v5 extras (binanceus taker file, universe/bus_*, v4 coinbase_{ETH..}, products.json)
        are not on the allow-list; an open during D-3 is refused. They are not consumed by the cycle_only panel."""
        c = ctx()
        rels = ("history/binanceus_BTCUSDT.csv", "history/universe/bus_ETH.csv",
                "history/coinbase_ETH.csv", "history/universe/coinbase_products.json")
        for rel in rels:
            stray = Path(c.root) / rel
            stray.parent.mkdir(parents=True, exist_ok=True)
            stray.write_text("x\n")
            with self.assertRaises(IO.PinError, msg=rel):
                with D3.refuse_unpinned(c):
                    open(stray).read()

    def test_src_file_outside_wf_v1_refused(self):
        c = ctx()
        with self.assertRaises(IO.PinError):
            with D3.refuse_unpinned(c):
                open(SRC / "data_v5.py").read()

    def test_manifest_must_list_every_read(self):
        c = ctx()
        rel, _s, tf = c.pins["d3_input_manifest"]
        b = (Path(c.root) / rel).read_bytes().decode().splitlines()
        cut = "\n".join(l for l in b if "fear_greed" not in l) + "\n"
        alt = Path(tempfile.mkdtemp()) / "m.csv"
        p = Path(c.root) / rel
        old = p.read_bytes()
        try:
            p.write_text(cut)
            c.pins["d3_input_manifest"] = (rel, IO._sha(cut.encode()), tf)
            with self.assertRaises(IO.PinError):
                D3.load_raw_pinned(c)
        finally:
            p.write_bytes(old)

    def test_placeholder_refused(self):
        c = ctx()
        rel, _s, tf = c.pins["d3_fred_dgs10"]
        c.pins["d3_fred_dgs10"] = (rel, None, tf)
        with self.assertRaises(D3.PinPending):
            D3.load_raw_pinned(c)
        with self.assertRaises(HD.HeldUntilSignoff):
            HD.d3_recheck_real(c, {"gate": {"x": 1}, "owner_ok": {"x": 1}})

    def test_real_config_lists_d3_placeholders(self):
        self.assertEqual(D3.pending_pins(IO.Ctx()), sorted(n for n, v in K.D3_PINS.items() if not v[1]))

    def test_ac_trace_child_loads_d3_inputs(self):
        r = HD.ac_trace(ctx(), code_root=REPO)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["d3_loaded"], r)
        self.assertEqual(r["d3_pending"], [])


class TestC_IdentityWithLiveRefit(unittest.TestCase):
    """(c): same 400 candidates and same selected outputs as the LIVE run_v5 refit on a fixture. Declared tolerance:
    EXACT (bit-for-bit objective arrays, identical top-10 indices, identical unrounded ensemble dicts and rounded rows).
    The live side runs the full-length panel with year-end snapshots (as run_v5.main); the pure side refits from data
    truncated before Y-01-01 (as D-3 does), so this also checks that truncation does not change the snapshot."""
    CUTS = (2019, 2022)

    def test_identity_exact(self):
        self.assertEqual(K.D3_TOLERANCE, "EXACT")
        c = ctx()
        raw = D3.load_raw_pinned(c)
        tmp = Path(tempfile.mkdtemp(prefix="wf_d3_id_"))
        with open(tmp / "in.pkl", "wb") as fh:
            pickle.dump({"fixture": True, "raw": raw, "n": K.D3_N, "seed": K.D3_SEED, "cuts": self.CUTS}, fh)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", MPLBACKEND="Agg")
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("wf_v1_d3_live_child.py")), str(tmp / "in.pkl"),
                            str(tmp / "out.pkl")], capture_output=True, text=True, env=env, timeout=3000)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        live = pickle.loads((tmp / "out.pkl").read_bytes())
        self.assertEqual(live["n_params"], 400)
        for y in self.CUTS:
            pure = D3.fit_detail(raw, y)
            L = live["out"][y]
            self.assertEqual(len(pure["objs"]), 400)
            self.assertTrue(np.array_equal(pure["objs"], L["objs"]), (y, np.max(np.abs(pure["objs"] - L["objs"]))))
            self.assertEqual(list(pure["top"]), list(L["top"]), y)
            self.assertEqual(pure["ensemble"], L["ensemble"], y)
            self.assertEqual(pure["row"], L["row"], y)
            self.assertGreater(len(set(np.round(L["objs"], 12))), 10, "fixture objective has too little spread")


class TestE_StopAndReport(unittest.TestCase):
    def _pinned(self, c):
        return {y: p for y, p in IO.load_v5_schedule(c)}

    def test_match_passes(self):
        c = ctx()
        P = self._pinned(c)
        calls = []
        r = D3.run_d3(c, cuts=tuple(P), fit=lambda raw, y: calls.append(y) or dict(P[y]))
        self.assertTrue(r["ok"]); self.assertEqual(calls, list(P))

    def test_difference_stops_without_refit(self):
        c = ctx()
        P = self._pinned(c)
        y0 = min(P)
        calls = []

        def fit(raw, y):
            calls.append(y)
            row = dict(P[y])
            if y == y0:
                row["top_th"] = float(row["top_th"]) + 0.001
            return row
        with self.assertRaises(D3.D3Differs) as cm:
            D3.run_d3(c, cuts=tuple(P), fit=fit)
        self.assertEqual(calls, list(P))                                  # each cut fitted exactly once; no retry
        self.assertIn(str(y0), cm.exception.report["differences"])
        self.assertIn("top_th", cm.exception.report["differences"][str(y0)])

    def test_held_path_propagates_stop(self):
        c = ctx()
        P = self._pinned(c)
        with self.assertRaises(D3.D3Differs):
            HD.d3_recheck_real(c, {"gate": {"x": 1}, "owner_ok": {"x": 1}},
                               fit_top10=lambda raw, y: dict(P[y], smooth=99), data={"px": {}}, cuts=tuple(P))

    @unittest.skipUnless(_UPI_CANDLE.exists() and _ORIG_PLAN.exists() and __import__("hashlib").sha256(_ORIG_PLAN.read_bytes()).hexdigest() == K.PLAN_SHA, _NO_REAL)
    def test_runner_stops_before_compute(self):
        from wf_v1 import runner as RN
        computed = []

        def first(*a, **k):
            raise D3.D3Differs({"differences": {"2019": {"x": [1, 2]}}})
        with self.assertRaises(D3.D3Differs):
            RN.run(tempfile.mkdtemp(), _gate=lambda *a, **k: {"ledger_tip_sha256": "t", "plan_sha256": K.PLAN_SHA},
                   _require=lambda *a, **k: None, ctx=ctx(), _compute=lambda c: computed.append(1), _first=first)
        self.assertEqual(computed, [])

    def test_no_retune_path_in_source(self):
        t = (SRC / "wf_v1/d3_pure.py").read_text()
        body = t[t.index("def run_d3"):]
        self.assertEqual(body.count("fit(raw, y)"), 1)
        for w in ("while ", "retry", "except D3Differs"):
            self.assertNotIn(w, body)


class TestA_NoneEqualsNaN(unittest.TestCase):
    """MUST A (Auditor memo 10f6bbbb): a blank reentry_up in the real pinned schedule reads as NaN; the refit returns
    None. Those must compare equal. A real value against a blank must still raise D3Differs. Uses the real pinned
    schedule rows only (no refit, no market data)."""
    CUTS = (2023, 2024, 2025)

    @classmethod
    def setUpClass(cls):
        cls.real = {y: p for y, p in IO.load_v5_schedule(IO.Ctx())}
        cls.ctx = IO.Ctx()

    def test_none_matches_blank_on_real_schedule(self):
        for y in self.CUTS:
            self.assertTrue(pd.isna(self.real[y]["reentry_up"]), y)
        def fit(raw, y):
            row = dict(self.real[y])
            row["reentry_up"] = None
            return row
        got = {y: fit(None, y) for y in self.CUTS}
        self.assertEqual(D3.compare(got, self.real, self.CUTS), {})
        r = HD.d3_recheck_pinned(self.ctx, fit, {}, cuts=self.CUTS)
        self.assertTrue(r["ok"], r)
        out = D3.run_d3(self.ctx, cuts=self.CUTS, fit=fit, raw={"px": {}})
        self.assertTrue(out["ok"])

    def test_real_value_against_blank_raises(self):
        def fit(raw, y):
            row = dict(self.real[y])
            row["reentry_up"] = 0.5 if y == 2023 else None
            return row
        with self.assertRaises(D3.D3Differs) as cm:
            D3.run_d3(self.ctx, cuts=self.CUTS, fit=fit, raw={"px": {}})
        self.assertIn("2023", cm.exception.report["differences"])
        self.assertIn("reentry_up", cm.exception.report["differences"]["2023"])
        r = HD.d3_recheck_pinned(self.ctx, fit, {}, cuts=self.CUTS)
        self.assertFalse(r["ok"])
        self.assertFalse(r["match"]["2023"])
        self.assertTrue(r["match"]["2024"])
        self.assertTrue(r["match"]["2025"])




if __name__ == "__main__":
    unittest.main()
