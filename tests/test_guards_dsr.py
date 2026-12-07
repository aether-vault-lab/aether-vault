"""DSR bar: project's existing formula, known values, and the team floor."""
import unittest
from guards.dsr import bar_yr, official_bar_yr, official_N, TEAM_FLOOR, NO_STATISTICAL_CLAIM


class T(unittest.TestCase):
    def test_known_bars_at_T_1439(self):
        self.assertEqual(round(bar_yr(50, 1439), 4), 1.3647)
        self.assertEqual(round(bar_yr(42, 1439), 4), 1.3488)

    def test_matches_cs_v03_stats(self):
        from cs_v03.stats import bar_yr as ref
        for n in (42, 50, 53, 56, 60):
            self.assertEqual(bar_yr(n, 1439), ref(n, 1439))

    def test_official_bar_uses_team_floor(self):
        self.assertEqual(TEAM_FLOOR, 56)
        self.assertEqual(official_N(53), 56)
        self.assertEqual(official_bar_yr(53, 1439), bar_yr(56, 1439))
        self.assertEqual(official_bar_yr(60, 1439), bar_yr(60, 1439))
        self.assertGreater(official_bar_yr(53, 1439), bar_yr(53, 1439))

    def test_official_bar_adds_grid_size(self):
        self.assertEqual(official_N(53, 26), 82)
        self.assertEqual(round(official_bar_yr(53, 3163, 26), 4), 1.1374)
        self.assertEqual(official_bar_yr(53, 3163, 26), bar_yr(82, 3163))

    def test_no_statistical_claim_constant(self):
        self.assertIn("NO STATISTICAL CLAIM", NO_STATISTICAL_CLAIM)
        self.assertIn("all-data-tuned final weights", NO_STATISTICAL_CLAIM)
