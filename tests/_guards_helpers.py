"""Synthetic fixture for guard tests: a temp repo root with plan, code, phase-1 outputs, a temp ledger and a temp manifest. Never touches the real manifest or ledger."""
import os, tempfile, shutil, unittest
from pathlib import Path
from guards import manifest as M
from guards import ledger as L


class FixturePath(type(Path())):
    """Fixture path for the synthetic repo root. Writing to an existing read-only (0444) file does chmod u+w, write, then restores
    the original mode: it models a tamperer who chmods first, so the tests keep exercising sha and listing detection while the
    guards enforce 0444 (Auditor ruling 1). Not used for anything under src/guards."""
    def _rw(self, fn, *a, **k):
        try:
            mode = os.stat(self).st_mode & 0o777
        except OSError:
            return fn(self, *a, **k)
        if mode & 0o200:
            return fn(self, *a, **k)
        os.chmod(self, mode | 0o200)
        try:
            return fn(self, *a, **k)
        finally:
            os.chmod(self, mode)

    def write_text(self, *a, **k):
        return self._rw(type(Path()).write_text, *a, **k)

    def write_bytes(self, *a, **k):
        return self._rw(type(Path()).write_bytes, *a, **k)


SEED_SRC_REL = "research/TD_V1_RESULTS_2026-12-06.md"


def seed_source():
    """B6: list form, repo-relative, verified on disk (a real, 0444, pinned repo file)."""
    return [{"path": SEED_SRC_REL, "sha256": M.sha(M.ROOT / SEED_SRC_REL)}]


class Base(unittest.TestCase):
    def setUp(self):
        self.root = FixturePath(tempfile.mkdtemp())
        for d in ("research", "src", "tests", "results/wf/phase1", "prereg-registry"):
            (self.root / d).mkdir(parents=True)
        (self.root / "research/PLAN.md").write_text("synthetic plan\n"); os.chmod(self.root / "research/PLAN.md", 0o444)
        (self.root / "src/code.py").write_text("x = 1\n")
        self.man = self.root / "prereg-registry/MANIFEST.jsonl"; self.man.write_bytes(b"")
        self.plan = M.sha(self.root / "research/PLAN.md")
        self.led = self.root / "prereg-registry/TRIAL_LEDGER.jsonl"
        L.init(self.led, "test")
        L.seed(53, seed_source(), "AV Quant", self.led)
        L.confirm_seed(53, "AV Auditor", "synthetic confirm", self.led)
        self.tip = L.tip_sha(self.led)

    def tearDown(self):
        for p in self.root.rglob("*"):
            try: os.chmod(p, 0o755 if p.is_dir() else 0o644)
            except OSError: pass
        shutil.rmtree(self.root, ignore_errors=True)

    def app(self, rec):
        return M.append_record(self.man, rec, genesis_ok=True)

    def frozen(self, prefix="WF", typed=True):
        rec = {"entry": f"{prefix} FROZEN plan", "author": "AV Quant",
               "plan": {"path": str(self.root / "research/PLAN.md"), "sha256": self.plan},
               "plan_sha256": self.plan}
        if typed:
            rec["record_type"] = "FROZEN"
        return self.app(rec)

    def code_frozen(self, prefix="WF", typed=True):
        code = self.root / "src/code.py"
        rec = {"entry": f"{prefix} CODE FROZEN", "author": "AV Quant", "plan_sha256": self.plan,
               "files": {str(code): {"sha256": M.sha(code)}}}
        if typed:
            rec["record_type"] = "CODE_FROZEN"
        return self.app(rec)

    def make_phase1(self, content="out\n"):
        d = self.root / "results/wf/phase1"
        (d / "selection.json").write_text(content)
        (d / "SHA256SUMS").write_text(f"{M.sha(d / 'selection.json')}  selection.json\n")
        if not hasattr(self, "ro_phase1"):
            # default: phase-1 outputs and SHA256SUMS are 0444 like a real run. A test class that defines ro_phase1() sets modes itself.
            for n in ("selection.json", "SHA256SUMS"):
                os.chmod(d / n, 0o444)
        return d / "SHA256SUMS"

    def _line_sha(self, typ):
        recs = M.records(self.man); lines = M.raw_lines(self.man)
        from guards.types import is_type
        i = [i for i, r in enumerate(recs) if is_type(r, typ)][-1]
        return M.sha_bytes(lines[i])

    def cf_line_sha(self):
        return self._line_sha("CODE_FROZEN")

    def fr_line_sha(self):
        return self._line_sha("FROZEN")

    def ok_rec(self, **kw):
        sums = self.root / "results/wf/phase1/SHA256SUMS"
        r = {"record_type": "AUDITOR_PHASE1_OK", "entry": "AUDITOR PHASE1 OK wf", "author": "AV Auditor",
             "plan_sha256": self.plan, "frozen_line_sha256": self.fr_line_sha(),
             "code_frozen_line_sha256": self.cf_line_sha(),
             "phase1_sha256sums_path": str(sums), "phase1_sha256sums_sha256": M.sha(sums),
             "ledger_tip_sha256": self.tip}
        r.update(kw); return r

    def decision(self, **kw):
        r = {"record_type": "ROUND_DECISION", "entry": "WF ROUND DECISION", "plan_sha256": self.plan, "final": "x"}
        r.update(kw); return r
