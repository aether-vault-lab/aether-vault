"""Citation rule + PROVISIONAL label, synthetic."""
import json, os
from _guards_helpers import Base
from guards import citation as C, manifest as M, GuardError
from guards.dsr import NO_STATISTICAL_CLAIM


class T(Base):
    def res(self, name="results/wf/r.json", content=None, mode=0o444):
        p = self.root / name; p.parent.mkdir(parents=True, exist_ok=True)
        C.write_result(p, content if content is not None else {"v": 1}, self.plan) if mode == 0o444 and content != "raw" else p.write_text("raw\n")
        os.chmod(p, mode); return p

    def list_in_manifest(self, p, entry="WF RESULTS"):
        typ = "RESULTS" if "RESULTS" in entry else "INFO"
        self.app({"record_type": typ, "entry": entry, "files": {M.rel(p, self.root): {"sha256": M.sha(p)}}})

    def test_conforming_file(self):
        p = self.res(); self.list_in_manifest(p)
        self.assertEqual(C.check_citation(p, self.man, self.root), [])

    def test_mode_0644_fails(self):
        p = self.res(); self.list_in_manifest(p); os.chmod(p, 0o644)
        self.assertTrue(any("0444" in x for x in C.check_citation(p, self.man, self.root)))

    def test_unpinned_fails_and_sha_anywhere_in_record_ok(self):
        p = self.res()
        self.app({"record_type": "INFO", "entry": "x"}); self.assertTrue(any("no manifest record" in x for x in C.check_citation(p, self.man, self.root)))
        self.app({"record_type": "INFO", "entry": "NOTE", "cites": {"sha": M.sha(p)}}); self.assertEqual(C.check_citation(p, self.man, self.root), [])

    def test_changed_after_pin_fails(self):
        p = self.res(); self.list_in_manifest(p); os.chmod(p, 0o644); p.write_text("changed\n"); os.chmod(p, 0o444)
        self.assertTrue(any("latest manifest entry" in x for x in C.check_citation(p, self.man, self.root)))

    def test_missing_and_exempt(self):
        self.app({"record_type": "INFO", "entry": "x"})
        self.assertTrue(C.check_citation("results/nope.json", self.man, self.root))
        self.assertEqual(C.check_citation("prereg-registry/MANIFEST.jsonl", self.man, self.root), [])
        self.assertEqual(C.check_citation("prereg-registry/TRIAL_LEDGER.jsonl", self.man, self.root), [])

    def test_src_and_tests_exempt_from_0444_rule_unless_run_code(self):
        src = self.root / "src/code.py"
        # not as_run_code: exempt, even at 0644 and unpinned
        self.assertEqual(C.check_citation(src, self.man, self.root, as_run_code=False), [])
        # as_run_code with no CODE FROZEN: fail
        self.assertTrue(any("CODE FROZEN" in x for x in C.check_citation(src, self.man, self.root, as_run_code=True)))
        self.frozen(); self.code_frozen()
        self.assertEqual(C.check_citation(src, self.man, self.root, as_run_code=True), [])
        src.write_text("x = 9\n")
        self.assertTrue(any("CODE FROZEN" in x for x in C.check_citation(src, self.man, self.root, as_run_code=True)))

    def test_audits_root_uses_0444_rule(self):
        p = self.res("audits/memo.md", "memo body")
        self.assertTrue(C.check_citation(p, self.man, self.root))  # unpinned
        self.list_in_manifest(p, "INFO memo")
        self.assertEqual(C.check_citation(p, self.man, self.root), [])

    def test_stamp_json_and_text(self):
        pj = self.res(); self.assertTrue(C.has_label(pj)); self.assertIn("PROVISIONAL", json.loads(pj.read_text())["label"])
        pm = self.res("results/wf/r.md", "body"); self.assertTrue(C.has_label(pm)); self.assertIn("body", pm.read_text())
        pc = self.res("results/wf/r.csv", "a,b"); self.assertTrue(C.has_label(pc))
        self.assertEqual(os.stat(pj).st_mode & 0o777, 0o444)
        with self.assertRaises(FileExistsError): C.write_result(pj, {"v": 2}, self.plan)

    def test_label_dropped_flagged_then_audit_clears(self):
        p = self.res("results/wf/r.md", "body"); os.chmod(p, 0o644); p.write_text("body only, label removed\n"); os.chmod(p, 0o444)
        self.assertTrue(C.check_label(p, self.man, self.root))
        self.app({"record_type": "AUDITOR_RESULTS_OK", "entry": "AUDITOR RESULTS OK", "author": "AV Auditor",
                  "files": {M.rel(p, self.root): {"sha256": M.sha(p)}}})
        self.assertEqual(C.check_label(p, self.man, self.root), [])

    def test_report_cites_conforming_result_with_label(self):
        p = self.res(); self.list_in_manifest(p)
        r = self.res("research/REP.md", f"See {M.rel(p, self.root)} for numbers.\n"); self.list_in_manifest(r, "WF REPORT")
        out = C.check_report(r, self.man, self.root); self.assertTrue(out["ok"], out); self.assertEqual(out["cited"], ["results/wf/r.json"])

    def test_report_citing_0644_file_fails(self):
        p = self.res(); self.list_in_manifest(p); os.chmod(p, 0o644)
        r = self.res("research/REP.md", "cites results/wf/r.json\n")
        self.assertFalse(C.check_report(r, self.man, self.root)["ok"])

    def test_report_citing_unpinned_file_fails(self):
        self.res(); r = self.res("research/REP.md", "cites results/wf/r.json\n")
        self.assertFalse(C.check_report(r, self.man, self.root)["ok"])

    def test_report_that_drops_label_fails(self):
        p = self.res(); self.list_in_manifest(p)
        r = self.root / "research/REP.md"; r.write_text("# Report\nsee results/wf/r.json\n"); os.chmod(r, 0o444); self.list_in_manifest(r, "WF REPORT")
        out = C.check_report(r, self.man, self.root); self.assertFalse(out["ok"]); self.assertTrue(any("PROVISIONAL" in x for x in out["problems"]))

    def test_report_citing_unlabelled_unaudited_result_fails(self):
        p = self.res("results/wf/raw.txt", "raw"); os.chmod(p, 0o444); self.list_in_manifest(p)
        r = self.res("research/REP.md", "see results/wf/raw.txt\n")
        out = C.check_report(r, self.man, self.root); self.assertFalse(out["ok"])

    def test_report_citing_src_as_run_code_must_match_code_frozen(self):
        r = self.res("research/REP.md", "run used src/code.py\n")
        out = C.check_report(r, self.man, self.root)
        self.assertFalse(out["ok"])
        self.frozen(); self.code_frozen()
        r2 = self.res("research/REP2.md", "run used src/code.py\n")
        out2 = C.check_report(r2, self.man, self.root)
        self.assertTrue(out2["ok"], out2)

    def test_stamp_refuses_conflicting_label(self):
        with self.assertRaises(GuardError): C.stamp({"label": "FINAL"})

    def test_final_weights_need_no_statistical_claim(self):
        p = self.root / "results/wf/final_weights.md"
        p.write_text("# all-data-tuned final weights\nSharpe 1.2\n"); os.chmod(p, 0o444)
        self.assertTrue(C.check_final_weights(p))
        stamped = C.stamp_final_weights("all-data-tuned final weights\nSharpe 1.2\n", self.plan)
        self.assertIn(NO_STATISTICAL_CLAIM, stamped)
        p2 = self.root / "results/wf/final_ok.md"
        C.write_result(p2, stamped if isinstance(stamped, str) else stamped, self.plan)
        self.assertFalse(C.check_final_weights(p2))
