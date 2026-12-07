"""Run gate + guarded_append, synthetic manifests only."""
import os
from pathlib import Path
from _guards_helpers import Base
from guards import gate as G, manifest as M, GuardError, ledger as L
from guards.gate import GateError
import verify_manifest_v63 as V


class T(Base):
    def full(self):
        self.frozen(); self.code_frozen(); self.make_phase1(); return self.guard_ok()

    def guard_ok(self):
        return G.guarded_append(self.ok_rec(), self.man, self.root, "WF", self.led)

    def gate(self, phase):
        return G.gate(phase, self.man, self.root, "WF", ledger=self.led)

    def test_happy_path_all_phases(self):
        self.full()
        for ph in ("phase1", "phase2", "decision", "holdout", "report", "walkforward", "final"):
            ev = self.gate(ph)
            self.assertEqual(ev["plan_sha256"], self.plan)
            self.assertIn("warnings", ev)
            self.assertEqual(ev["frozen_line_sha256"], self.fr_line_sha())
            self.assertEqual(ev["code_frozen_line_sha256"], self.cf_line_sha())
        ev = self.gate("holdout")
        self.assertEqual(ev["auditor_phase1_ok_line"], 3)
        self.assertEqual(ev["ledger_tip_sha256"], self.tip)

    def test_verify_runs_first_and_passes(self):
        self.full()
        ok, msg = V.verify(path=self.man, check_files=True)
        self.assertTrue(ok, msg)
        self.gate("holdout")

    def test_verify_failure_refuses_gate(self):
        self.full()
        code = self.root / "src/code.py"
        code.write_text("x = 2\n")  # absolute path is in the CODE FROZEN files map
        with self.assertRaisesRegex(GateError, "cited pin drift|code drift|plan on disk"):
            self.gate("phase1")

    def test_no_frozen(self):
        with self.assertRaises(GateError): self.gate("phase1")

    def test_no_code_frozen(self):
        self.frozen()
        with self.assertRaises(GateError): self.gate("phase1")

    def test_code_frozen_wrong_plan_sha(self):
        self.frozen()
        code = self.root / "src/code.py"
        self.app({"record_type": "CODE_FROZEN", "entry": "WF CODE FROZEN", "plan_sha256": "0" * 64,
                  "files": {str(code): {"sha256": M.sha(code)}}})
        with self.assertRaises(GateError): self.gate("phase1")

    def test_phase1_requires_auditor_signoff_later_phases_need_phase1_ok(self):
        self.frozen(); self.code_frozen()
        with self.assertRaises(GateError): self.gate("phase1")
        self.make_phase1()
        for ph in ("phase2", "decision", "holdout", "report", "final"):
            with self.assertRaises(GateError): self.gate(ph)

    def test_plan_drift(self):
        self.full(); os.chmod(self.root / "research/PLAN.md", 0o644); (self.root / "research/PLAN.md").write_text("edited\n")
        with self.assertRaisesRegex(GateError, "plan on disk"): self.gate("phase1")

    def test_code_drift_caught_after_verify_if_relative(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        with self.assertRaises(GateError): self.gate("phase1")

    def test_phase1_sums_changed_after_ok(self):
        self.full(); (self.root / "results/wf/phase1/SHA256SUMS").write_text("tampered\n")
        with self.assertRaisesRegex(GateError, "SHA256SUMS on disk"): self.gate("holdout")

    def test_phase1_output_changed_after_ok(self):
        self.full(); (self.root / "results/wf/phase1/selection.json").write_text("changed\n")
        with self.assertRaisesRegex(GateError, "does not match disk"): self.gate("holdout")

    def test_ok_not_by_auditor_or_wrong_cf_line(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.ok_rec(author="AV Quant"))
        with self.assertRaisesRegex(GateError, "not authored by the Auditor"): self.gate("phase2")

    def test_ok_cites_wrong_code_frozen_line(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.ok_rec(code_frozen_line_sha256="1" * 64))
        with self.assertRaisesRegex(GateError, "CODE FROZEN line sha"): self.gate("phase2")

    def test_ok_cites_wrong_frozen_line(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.ok_rec(frozen_line_sha256="1" * 64))
        with self.assertRaisesRegex(GateError, "FROZEN line sha"): self.gate("phase2")

    def test_ok_cites_wrong_or_stale_ledger_tip(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.ok_rec(ledger_tip_sha256="2" * 64))
        with self.assertRaisesRegex(GateError, "ledger tip"): self.gate("phase2")

    def test_ledger_append_after_ok_invalidates_tip(self):
        self.full()
        self.gate("holdout")
        L.log_trial(self.plan, "extra", path=self.led)
        with self.assertRaisesRegex(GateError, "ledger tip"): self.gate("holdout")

    def test_ok_missing_one_of_five_shas(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        for k in ("plan_sha256", "frozen_line_sha256", "code_frozen_line_sha256", "phase1_sha256sums_sha256", "ledger_tip_sha256"):
            rec = self.ok_rec(); rec.pop(k)
            with self.assertRaises(GateError):
                G.guarded_append(rec, self.man, self.root, "WF", self.led)

    def test_ok_for_other_plan_does_not_count(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.ok_rec(plan_sha256="2" * 64))
        with self.assertRaisesRegex(GateError, "AUDITOR"): self.gate("phase2")

    def test_guarded_append_refuses_decision_before_auditor_ok(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        before = self.man.read_bytes()
        with self.assertRaisesRegex(GateError, "AUDITOR PHASE1 OK"):
            G.guarded_append(self.decision(), self.man, self.root, "WF", self.led)
        self.assertEqual(before, self.man.read_bytes())

    def test_guarded_append_refuses_results_and_holdout_records_before_ok(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        for e, typ in (("WF RESULTS one run", "RESULTS"), ("WF HOLDOUT SCORE", "HOLDOUT_SCORE")):
            with self.assertRaises(GateError):
                G.guarded_append(self.decision(entry=e, record_type=typ), self.man, self.root, "WF", self.led)

    def test_guarded_append_decision_needs_plan_sha_and_type(self):
        self.full()
        with self.assertRaisesRegex(GateError, "plan_sha256"):
            G.guarded_append({"record_type": "ROUND_DECISION", "entry": "WF ROUND DECISION"}, self.man, self.root, "WF", self.led)
        with self.assertRaisesRegex(GateError, "record_type"):
            G.guarded_append({"entry": "WF ROUND DECISION", "plan_sha256": self.plan}, self.man, self.root, "WF", self.led)

    def test_guarded_append_decision_ok_after_auditor(self):
        self.full(); n, *_ = G.guarded_append(self.decision(), self.man, self.root, "WF", self.led); self.assertEqual(n, 4)
        self.gate("report")

    def test_raw_out_of_order_append_is_caught_by_gate(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        self.app(self.decision()); self.app(self.ok_rec())
        with self.assertRaisesRegex(GateError, "out of order"): self.gate("holdout")

    def test_legacy_typeless_records_still_detected(self):
        """Entry-text regex classifies typeless legacy lines; the five-sha OK still required for later phases."""
        self.frozen(typed=False); self.code_frozen(typed=False); self.make_phase1()
        with self.assertRaises(GateError): self.gate("phase1")
        with self.assertRaises(GateError): self.gate("holdout")
        # typeless restricted line already in the chain is still 'restricted' for out-of-order
        self.app({"entry": "WF ROUND DECISION", "plan_sha256": self.plan})
        self.app(self.ok_rec())
        with self.assertRaisesRegex(GateError, "out of order"): self.gate("holdout")

    def test_auditor_ok_append_validated_before_landing(self):
        self.frozen(); self.code_frozen(); self.make_phase1()
        before = self.man.read_bytes()
        with self.assertRaises(GateError):
            G.guarded_append(self.ok_rec(phase1_sha256sums_sha256="3" * 64), self.man, self.root, "WF", self.led)
        with self.assertRaises(GateError):
            G.guarded_append(self.ok_rec(code_frozen_line_sha256="4" * 64), self.man, self.root, "WF", self.led)
        with self.assertRaises(GateError):
            G.guarded_append(self.ok_rec(frozen_line_sha256="4" * 64), self.man, self.root, "WF", self.led)
        with self.assertRaises(GateError):
            G.guarded_append(self.ok_rec(plan_sha256="5" * 64), self.man, self.root, "WF", self.led)
        with self.assertRaises(GateError):
            G.guarded_append(self.ok_rec(ledger_tip_sha256="6" * 64), self.man, self.root, "WF", self.led)
        self.assertEqual(before, self.man.read_bytes())

    def test_broken_chain_refused(self):
        self.full(); os.chmod(self.man, 0o644)
        lines = self.man.read_bytes().splitlines(); lines[0] = lines[0].replace(b"AV Quant", b"AV Quanx")
        self.man.write_bytes(b"\n".join(lines) + b"\n")
        with self.assertRaisesRegex(GateError, "chain"): self.gate("phase1")
        with self.assertRaises(GuardError): self.app({"entry": "x"})

    def test_manifest_stays_0444_and_unknown_phase(self):
        self.full(); self.assertEqual(os.stat(self.man).st_mode & 0o777, 0o444)
        with self.assertRaises(GateError): self.gate("phase9")

    def test_other_prefix_isolated(self):
        self.full()
        with self.assertRaises(GateError): G.gate("phase1", self.man, self.root, "ZZ", ledger=self.led)

    def test_manifest_append_routes_restricted_and_refuses_before_ok(self):
        from guards import append as MA
        self.frozen(); self.code_frozen(); self.make_phase1()
        before = self.man.read_bytes()
        with self.assertRaises(GateError):
            MA.append(self.decision(), manifest=self.man, root=self.root, prefix="WF", ledger=self.led)
        self.assertEqual(before, self.man.read_bytes())
        # unrestricted INFO still appends directly
        n, *_ = MA.append({"record_type": "INFO", "entry": "WF NOTE"}, manifest=self.man, root=self.root, prefix="WF")
        self.assertGreaterEqual(n, 0)
        self.guard_ok()
        n, h, line_sha, ts = MA.append(self.decision(), manifest=self.man, root=self.root, prefix="WF", ledger=self.led)
        self.assertTrue(h and line_sha and ts)
        self.gate("report")

    def test_unrelated_pin_drift_is_warning(self):
        self.full()
        o = self.root / "research/other.md"; o.write_text("pinned\n"); os.chmod(o, 0o444)
        self.app({"record_type": "INFO", "entry": "PIN other", "files": {str(o): {"sha256": M.sha(o)}}})
        os.chmod(o, 0o644); o.write_text("drifted\n")
        ev = self.gate("holdout")
        self.assertTrue(any(str(o) in w for w in ev["warnings"]))

    def test_unrelated_pin_missing_is_warning(self):
        self.full()
        o = self.root / "research/other.md"; o.write_text("pinned\n"); os.chmod(o, 0o444)
        self.app({"record_type": "INFO", "entry": "PIN other", "files": {str(o): {"sha256": M.sha(o)}}})
        o.unlink()
        ev = self.gate("phase1")
        self.assertTrue(any(str(o) in w for w in ev["warnings"]))

    def test_cited_pin_drift_refuses(self):
        self.full(); (self.root / "src/code.py").write_text("x = 99\n")
        with self.assertRaises(GateError): self.gate("phase1")

    def test_chain_break_still_refuses(self):
        self.full()
        os.chmod(self.man, 0o644); b = bytearray(self.man.read_bytes()); i = b.index(b"AV Quant"); b[i] = ord("X"); self.man.write_bytes(bytes(b)); os.chmod(self.man, 0o444)
        with self.assertRaisesRegex(GateError, "chain"): self.gate("phase1")
