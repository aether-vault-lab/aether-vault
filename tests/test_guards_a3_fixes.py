"""AV Quant tests for the A3 re-review fixes (B1-B11, ruling 1, D-6, the 4:57 PM WF counting ruling, sd_yr).
Synthetic temp roots/ledgers only. Run: PYTHONPATH=src:tests python3 -m unittest tests.test_guards_a3_fixes -v"""
import os, shutil, tempfile, unittest
from pathlib import Path
from _guards_helpers import Base, seed_source
from guards import ledger as L, dsr as D, citation as C, manifest as M, gate as G, append as A
from guards.manifest import GuardError
from guards.types import author_is_auditor

P = "a" * 64


class CountingBase(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.lp = self.d / "TRIAL_LEDGER.jsonl"; L.init(self.lp, "t")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def seeded(self, n):
        L.seed(n, seed_source(), "AV Quant", self.lp); L.confirm_seed(n, "AV Auditor", "ok", self.lp)

    def wf_procedures(self, grids=(21, 21, 21, 21, 25)):
        for i, g in enumerate(grids):
            spec = {k: 1 for k in L.PROCEDURE_FIELDS}; spec["search_space"] = [f"opt{j}" for j in range(g)]; spec["costs"] = f"lam{i}"
            L.log_procedure(P, f"wf-{i}", spec, grid_size=g, path=self.lp)


class Counting(CountingBase):
    def test_pinned_216_and_165_for_seeds_53_and_54(self):  # v17 re-pin (frozen plan 6f347c91, §12 step 1)
        for seed in (53, 54):
            with self.subTest(seed=seed):
                self.tearDown(); self.setUp(); self.seeded(seed); self.wf_procedures()
                self.assertEqual(L.read_N_bar(self.lp), 56 + 109, "five PROCEDURE rows: grid 109, none added before the floor")
                self.assertEqual(L.official_breakdown(self.lp)["N_bar"], 165)
                for i in range(51): L.log_considered(P, f"C{i + 1:02d}", 1, path=self.lp)
                self.assertEqual(L.read_N_bar(self.lp), 216)
                b = L.official_breakdown(self.lp)
                self.assertEqual((b["floored_base"], b["grid"], b["considered"], b["N_bar"]), (56, 109, 51, 216))

    def test_procedure_rows_not_added_before_floor(self):
        self.seeded(53); self.wf_procedures()
        self.assertEqual(L.read_N(self.lp), 58)                      # raw trial count includes the 5 procedures
        self.assertEqual(L.read_N_bar(self.lp), 165)                 # the bar does not (procedures are not added before the floor)

    def test_grid_rows_form_gives_same_numbers(self):
        self.seeded(54)
        spec = {k: 1 for k in L.PROCEDURE_FIELDS}; L.log_procedure(P, "wf", spec, path=self.lp)
        for i, g in enumerate((21, 21, 21, 21, 25)): L.log_grid(P, f"g{i}", g, path=self.lp)
        self.assertEqual(L.read_N_bar(self.lp), 165)
        for i in range(51): L.log_considered(P, f"c{i}", 1, path=self.lp)
        self.assertEqual(L.read_N_bar(self.lp), 216)

    def test_procedure_and_grid_rows_for_the_same_grid_are_not_double_counted(self):
        self.seeded(53); self.wf_procedures()
        for i, g in enumerate((21, 21, 21, 21, 25)): L.log_grid(P, f"g{i}", g, path=self.lp)
        self.assertEqual(L.read_N_bar(self.lp), 165)

    def test_trials_before_plan_are_in_the_base(self):
        L.seed(60, seed_source(), "q", self.lp); L.confirm_seed(60, "AV Auditor", "ok", self.lp)
        L.log_trial(P, "t1", path=self.lp); L.log_trial(P, "t2", path=self.lp)
        self.assertEqual(L.read_N_bar(self.lp), 62)
        self.wf_procedures(); self.assertEqual(L.read_N_bar(self.lp), 62 + 109)

    def test_considered_not_in_read_N_and_validated(self):
        self.seeded(53); L.log_considered(P, "c", 51, path=self.lp)
        self.assertEqual(L.read_N(self.lp), 53); self.assertEqual(L.read_N_bar(self.lp), 56 + 51)
        for bad in (0, -1, 1.5, True):
            with self.assertRaises(GuardError): L.log_considered(P, "x", bad, path=self.lp)
        with self.assertRaises(GuardError): L.log_considered(P, "c", 1, path=self.lp)

    def test_breakdown_reproducible_from_rows_and_tip(self):
        self.seeded(53); self.wf_procedures(); tip = L.tip_sha(self.lp)
        L.log_considered(P, "late", 51, path=self.lp)
        self.assertEqual(L.official_breakdown(self.lp, upto_tip=tip)["N_bar"], 165)
        self.assertEqual(L.official_breakdown(self.lp)["N_bar"], 216)
    def test_considered_as_trial_is_not_the_official_count(self):  # v17: 51 cut items as TRIAL would give 213
        self.seeded(53); self.wf_procedures()
        for i in range(51): L.log_trial(P, f"cut{i}", path=self.lp)
        self.assertEqual(L.read_N_bar(self.lp), 213)
        self.assertNotEqual(L.read_N_bar(self.lp), 216)

    def test_B3_no_grid_size_override(self):
        self.seeded(53); self.wf_procedures()
        with self.assertRaises(TypeError): L.read_N_bar(self.lp, grid_size=0)

    def test_B4_search_space_derivation(self):
        self.seeded(53)
        spec = {k: 1 for k in L.PROCEDURE_FIELDS}; spec["search_space"] = {"a": [1, 2, 3], "b": [1, 2]}
        with self.assertRaises(GuardError): L.log_procedure(P, "p", spec, grid_size=5, path=self.lp)
        L.log_procedure(P, "p", spec, path=self.lp)                    # no declared grid: derived 6 counts
        self.assertEqual(L.read_N_bar(self.lp), 56 + 6)
        self.assertEqual(L.search_space_size([1] * 18), 18); self.assertEqual(L.search_space_size(1), 1)

    def test_B5_require_procedure_needs_tip(self):
        self.seeded(53); spec = {k: 1 for k in L.PROCEDURE_FIELDS}; L.log_procedure(P, "p", spec, path=self.lp)
        tip = L.tip_sha(self.lp)
        self.assertEqual(L.require_procedure(spec, self.lp, tip)["trial_id"], "p")
        with self.assertRaises(GuardError): L.require_procedure(spec, self.lp)
        with self.assertRaises(GuardError): L.require_procedure(spec, self.lp, "0" * 64)


class DsrSd(unittest.TestCase):
    def test_bar_at_216_by_sd(self):  # v17 re-pin
        self.assertEqual(round(D.bar_yr(216, 3163), 4), 1.2152)
        self.assertEqual(round(D.bar_yr(216, 3163, 0.235), 4), 1.2152)
        self.assertEqual(round(D.bar_yr(216, 3163, 0.40), 4), 1.6762)
        self.assertEqual(round(D.bar_yr(216, 3163, 0.60), 4), 2.2351)
        self.assertEqual(round(D.official_bar_yr(54, 3163, 109, 51), 4), 1.2152)
        self.assertEqual(round(D.official_bar_yr(54, 3163, 109, 51, sd_yr=0.40), 4), 1.6762)
        self.assertAlmostEqual(D.bar_daily(216, 3163, 0.40) * 365 ** 0.5, D.bar_yr(216, 3163, 0.40))

    def test_bar_at_165_by_sd(self):  # v17: no-CONSIDERED sensitivity
        self.assertEqual(round(D.bar_yr(165, 3163), 4), 1.1944)
        self.assertEqual(round(D.bar_yr(165, 3163, 0.40), 4), 1.6407)
        self.assertEqual(round(D.bar_yr(165, 3163, 0.60), 4), 2.1819)


    def test_old_known_values_unchanged(self):
        self.assertEqual(round(D.bar_yr(50, 1439), 4), 1.3647); self.assertEqual(round(D.bar_yr(42, 1439), 4), 1.3488)
        self.assertEqual(round(D.official_bar_yr(54, 3163, 26), 4), 1.1374)

    def test_sd_validated(self):
        for bad in (0, -0.1, None):
            with self.assertRaises(ValueError): D.bar_daily(100, 3000, bad)


class SeedSources(CountingBase):
    def setUp(self):
        super().setUp(); self.root = Path(tempfile.mkdtemp()); (self.root / "research").mkdir()
        self.f = self.root / "research/src.md"; self.f.write_text("seed source\n"); self.h = M.sha(self.f)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True); super().tearDown()

    def seed(self, src): return L.seed(5, src, "q", self.lp, root=self.root)

    def test_good_list(self):
        self.seed([{"path": "research/src.md", "sha256": self.h}])

    def test_bad_lists(self):
        out = self.root / "outside.md"; out.write_text("x\n"); os.symlink(self.f, self.root / "research/ln.md")
        for bad in ([], "", "trust me deadbeef00", "abcdef12", [{"path": "research/src.md"}], ["research/src.md"],
                    [{"path": "research/src.md", "sha256": "0" * 64}], [{"path": "research/nope.md", "sha256": self.h}],
                    [{"path": str(self.f), "sha256": self.h}], [{"path": "research/../outside.md", "sha256": M.sha(out)}],
                    [{"path": "research/./src.md", "sha256": self.h}], [{"path": "research/ln.md", "sha256": self.h}],
                    [{"path": "research/src.md", "sha256": self.h, "x": 1}],
                    [{"path": "research/src.md", "sha256": self.h}, {"path": "research/src.md", "sha256": self.h}]):
            with self.assertRaises(GuardError, msg=str(bad)): self.seed(bad)

    def test_string_with_a_real_sha_is_normalised_to_a_list_only_when_it_resolves(self):
        self.seed(f"note: src.md sha {self.h[:10]}")
        import json
        rows = [json.loads(x) for x in self.lp.read_bytes().splitlines()]
        self.assertEqual(rows[-1]["source"], [{"path": "research/src.md", "sha256": self.h}])


class GateFixes(Base):
    def test_B2_author_exactness(self):
        for a, ok in (("AV Auditor", True), ("AV Auditor (executor)", True), ("AV Auditorium", False), ("AV Auditor-x", False),
                      ("av auditor", False), (" AV Auditor", False), ("AV Auditor ()", False), ("AV Auditor (a) b", False), ("", False), (None, False)):
            self.assertEqual(author_is_auditor(a), ok, a)

    def test_B1_hidden_file_blocks_gate_and_guarded_append(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        (self.root / "results/wf/phase1/.hidden").write_text("x")
        b = self.man.read_bytes()
        with self.assertRaises(GuardError): G.guarded_append(self.ok_rec(), self.man, self.root, "WF", self.led)
        self.assertEqual(self.man.read_bytes(), b)

    def test_ruling1_0444_enforced_and_default_fixture_is_0444(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        d = self.root / "results/wf/phase1"
        self.assertEqual(os.stat(d / "SHA256SUMS").st_mode & 0o777, 0o444)
        G.guarded_append(self.ok_rec(), self.man, self.root, "WF", self.led)
        for n in ("SHA256SUMS", "selection.json"):
            os.chmod(d / n, 0o644)
            with self.assertRaises(GuardError, msg=n): G.gate("holdout", self.man, self.root, "WF", ledger=self.led)
            os.chmod(d / n, 0o444)
        self.assertEqual(G.gate("holdout", self.man, self.root, "WF", ledger=self.led)["plan_sha256"], self.plan)

    def test_B9_unknown_record_type_refused_known_accepted(self):
        with self.assertRaises(GuardError): A.append({"entry": "PIN x", "record_type": "free text"}, manifest=self.man, root=self.root)
        A.append({"entry": "PIN x", "record_type": "INFO", "files": {}}, manifest=self.man, root=self.root)
        A.append({"entry": "legacy typeless pin", "files": {}}, manifest=self.man, root=self.root)

    def test_B8_suffix_pin_is_a_warning(self):
        self.frozen(); self.code_frozen()
        o = self.root / "other/src/code.py"; o.parent.mkdir(parents=True); o.write_text("a\n")
        self.app({"record_type": "INFO", "entry": "PIN other", "files": {str(o): {"sha256": M.sha(o)}}}); o.write_text("b\n")
        self.make_phase1(); G.guarded_append(self.ok_rec(), self.man, self.root, "WF", self.led)
        ev = G.gate("phase1", self.man, self.root, "WF", ledger=self.led)
        self.assertTrue(any("other/src/code.py" in w for w in ev["warnings"]))


class CiteFixes(Base):
    def setUp(self):
        super().setUp()
        for d in ("results", "audits"): (self.root / d).mkdir(exist_ok=True)
        self.td = self.root / "research/TD_V1.md"; self.td.write_text("results with no label inside\n"); os.chmod(self.td, 0o444)
        self.app({"record_type": "INFO", "entry": "PIN td", "files": {str(self.td): {"sha256": M.sha(self.td)}}})
        self.rep = self.root / "report.md"

    def chk(self, text, label=True):
        self.rep.write_text(("PROVISIONAL, NOT AUDITED\n" if label else "") + text); return C.check_report(self.rep, self.man, self.root)

    def test_report_citing_unlabelled_pinned_research_must_carry_label(self):
        self.assertTrue(self.chk("per research/TD_V1.md the result is x\n")["ok"])
        r = self.chk("per research/TD_V1.md the result is x\n", label=False)
        self.assertFalse(r["ok"]); self.assertTrue(any("must carry" in p for p in r["problems"]))

    def test_label_still_required_when_report_audited_but_cites_unaudited_file(self):
        self.rep.write_text("per research/TD_V1.md\n"); os.chmod(self.rep, 0o444)
        self.app({"record_type": "AUDITOR_RESULTS_OK", "entry": "AUDITOR RESULTS OK rep", "author": "AV Auditor",
                  "files": {"report.md": {"sha256": M.sha(self.rep)}}})
        self.assertFalse(C.check_report(self.rep, self.man, self.root)["ok"])

    def test_B7_forms(self):
        h = M.sha(self.td)
        u = self.root / "research/unpinned.md"; u.write_text("zz\n"); hu = M.sha(u)
        for t in (f"sha256 `{hu[:12]}`", f"sha256: {hu[:12]}", f"(sha {hu[:10]})", f"({hu[:8]}…)", "research/unpinned.md:3", "`research/unpinned.md`"):
            self.assertFalse(self.chk(f"see {t} ok\n")["ok"], t)
        (self.root / "results/x.parquet").write_text("p"); self.assertFalse(self.chk("see results/x.parquet\n")["ok"])
        (self.root / "results/run1").mkdir(); (self.root / "results/run1/a.json").write_text("{}")
        self.assertFalse(self.chk("outputs in results/run1/\n")["ok"])
        self.assertTrue(self.chk("everything lands under results/ in general\n")["ok"])

    def test_B10_warning_text_must_be_exact(self):
        w = "UNRELATED PIN DRIFT: src/monitor.py: sha256 mismatch (disk a vs manifest b)"
        p = self.root / "results/res.md"; C.write_result(p, "mentions src/monitor.py only\n", self.plan)
        self.assertTrue(C.check_unrelated_warnings(p, [w]))
        q = self.root / "results/res.json"; C.write_result(q, {"x": 1}, self.plan, warnings=[w]); self.assertEqual(C.check_unrelated_warnings(q, [w]), [])
        r = self.root / "results/res2.md"; C.write_result(r, "b\n", self.plan, warnings=[w]); self.assertEqual(C.check_unrelated_warnings(r, [w]), [])


if __name__ == "__main__":
    unittest.main()
