"""Trial ledger, temp files only."""
import os, tempfile, unittest
from pathlib import Path
from guards import ledger as L, GuardError, manifest as M
from guards.dsr import TEAM_FLOOR, official_N
from _guards_helpers import seed_source

P = "a" * 64
SPEC = dict(search_space={"w": [0.5, 1]}, objective="after_cost_log", block_length="1Q",
            start_date="2018-04-01", costs={"fee": 0.005}, tie_break="stay")


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.p = self.d / "TRIAL_LEDGER.jsonl"

    def tearDown(self):
        for f in self.d.glob("*"):
            try: os.chmod(f, 0o644)
            except OSError: pass

    def test_init_creates_0444_and_refuses_overwrite(self):
        L.init(self.p, "t"); self.assertEqual(os.stat(self.p).st_mode & 0o777, 0o444)
        with self.assertRaises(GuardError): L.init(self.p, "t")
        self.assertEqual(M.verify_chain(self.p, "ledger_hash"), [])

    def test_unseeded_refuses_N(self):
        L.init(self.p)
        with self.assertRaisesRegex(GuardError, "not seeded"): L.read_N(self.p)

    def test_N_from_ledger_seed_trials_grid_does_not_add(self):
        L.init(self.p); L.seed(53, seed_source(), "AV Quant", self.p)
        with self.assertRaisesRegex(GuardError, "not confirmed"): L.read_N(self.p)
        self.assertEqual(L.read_N(self.p, require_confirmed=False), 53)
        L.log_trial(P, "B1", "variant", {"k": 1}, self.p); L.log_trial(P, "B2", path=self.p)
        L.log_grid(P, "g1", 12, {"w": [1, 2]}, self.p)   # reference only
        self.assertEqual(L.read_N(self.p, False), 55)    # 53 + 2 trials; grid does not add
        L.confirm_seed(53, "AV Auditor", "documented N=53", self.p)
        self.assertEqual(L.read_N(self.p), 55)
        # grid was logged (12) so official N = max(55, 56) + 12 = 68
        self.assertEqual(L.read_N_bar(self.p), TEAM_FLOOR + 12)
        self.assertEqual(L.summary(self.p)["logged"], 2)

    def test_never_firing_candidate_still_counts(self):
        L.init(self.p); L.seed(0, seed_source(), "q", self.p); L.log_trial(P, "never_fires", "variant", path=self.p)
        self.assertEqual(L.summary(self.p)["N"], 1)

    def test_procedure_counts_one_grid_size_reference_changed_spec_is_new(self):
        L.init(self.p); L.seed(53, seed_source(), "q", self.p); L.confirm_seed(53, "AV Auditor", "n", self.p)
        h = L.procedure_spec_hash(SPEC)
        L.log_procedure(P, "WF-1", SPEC, grid_size=24, path=self.p)
        self.assertEqual(L.read_N(self.p), 54)
        self.assertEqual(L.read_N_bar(self.p), TEAM_FLOOR + 24)
        with self.assertRaises(GuardError): L.log_procedure(P, "WF-1", SPEC, path=self.p)          # duplicate id
        with self.assertRaises(GuardError): L.log_procedure(P, "WF-1b", SPEC, path=self.p)         # same spec
        changed = dict(SPEC, block_length="2Q")
        self.assertNotEqual(L.procedure_spec_hash(changed), h)
        L.log_procedure(P, "WF-2", changed, grid_size=24, path=self.p)                             # new trial
        self.assertEqual(L.read_N(self.p), 55)
        # missing field refused
        with self.assertRaisesRegex(GuardError, "missing"): L.procedure_spec_hash({"objective": "x"})

    def test_official_N_floor(self):
        self.assertEqual(official_N(53), 56)
        self.assertEqual(official_N(56), 56)
        self.assertEqual(official_N(60), 60)
        self.assertEqual(official_N(53, 26), 82)
        self.assertEqual(official_N(60, 26), 86)

    def test_duplicates_and_bad_args(self):
        L.init(self.p); L.seed(1, seed_source(), "q", self.p); L.log_trial(P, "B1", path=self.p)
        with self.assertRaises(GuardError): L.log_trial(P, "B1", path=self.p)
        with self.assertRaises(GuardError): L.log_trial(P, "B9", "bogus", path=self.p)
        with self.assertRaises(GuardError): L.log_grid(P, "g", 0, path=self.p)
        with self.assertRaises(GuardError): L.seed(2, seed_source(), "q", self.p)
        L.log_grid(P, "g", 3, path=self.p)
        with self.assertRaises(GuardError): L.log_grid(P, "g", 3, path=self.p)

    def test_seed_rules(self):
        L.init(self.p)
        for bad in (-1, 1.5, True, "56"):
            with self.assertRaises(GuardError): L.seed(bad, "s", "q", self.p)
        with self.assertRaises(GuardError): L.seed(5, "", "q", self.p)
        L.log_trial(P, "B1", path=self.p)
        with self.assertRaisesRegex(GuardError, "before any trial"): L.seed(5, seed_source(), "q", self.p)

    def test_confirm_needs_auditor_and_seed(self):
        L.init(self.p)
        with self.assertRaises(GuardError): L.confirm_seed(5, "AV Auditor", "n", self.p)
        L.seed(5, seed_source(), "q", self.p)
        with self.assertRaises(GuardError): L.confirm_seed(5, "AV Quant", "n", self.p)
        L.confirm_seed(5, "AV Auditor", "n", self.p)
        with self.assertRaises(GuardError): L.confirm_seed(6, "AV Auditor", "n", self.p)

    def test_tamper_detected(self):
        L.init(self.p); L.seed(53, seed_source(), "q", self.p); L.log_trial(P, "B1", path=self.p)
        os.chmod(self.p, 0o644); t = self.p.read_text().replace('"n": 53', '"n": 5'); self.p.write_text(t)
        with self.assertRaisesRegex(GuardError, "chain broken"): L.read_N(self.p, False)
        with self.assertRaises(GuardError): L.log_trial(P, "B2", path=self.p)

    def test_deleted_line_detected(self):
        L.init(self.p); L.seed(53, seed_source(), "q", self.p); L.log_trial(P, "B1", path=self.p); L.log_trial(P, "B2", path=self.p)
        os.chmod(self.p, 0o644); ls = self.p.read_text().splitlines(); del ls[2]; self.p.write_text("\n".join(ls) + "\n")
        with self.assertRaisesRegex(GuardError, "chain broken"): L.read_N(self.p, False)

    def test_stays_0444_after_appends(self):
        L.init(self.p); L.seed(1, seed_source(), "q", self.p); L.log_trial(P, "B1", path=self.p)
        self.assertEqual(os.stat(self.p).st_mode & 0o777, 0o444)
