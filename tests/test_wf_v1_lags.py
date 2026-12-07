"""Per-series availability lags (AV Auditor memo 6423fe79 MUST 2; memo bbba775e section 5 note 3; signoff condition).
For a decision at the close of day D the loader-side voters read no funding row later than D-1, no metrics (OI) row
later than D-2, no Kraken liquidation row later than D-1 (medians over the 30 present days strictly before that),
no stablecoin row later than D-2 and no E3 bar closing later than D+1 00:00 - 66 h. Each check has a fixture that
FAILS when the lag is set to zero (the test asserts that failure). Synthetic data only."""
import inspect
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wf_v1 import config as K, voters as VT  # noqa: E402

CAL = pd.date_range("2021-01-01", "2021-06-30", freq="D")
RNG = np.random.default_rng(3)


def tag(o, tf):
    o.attrs["timeframe"] = tf
    return o


def funding():
    ts = pd.date_range(pd.Timestamp("2020-12-01", tz="UTC"), pd.Timestamp("2021-06-30 16:00", tz="UTC"), freq="8h")
    return tag(pd.DataFrame({"ts_utc": ts, "funding_rate": RNG.normal(0, 1e-4, len(ts))}), "8h")


def oi():
    ts = pd.date_range(pd.Timestamp("2020-12-01", tz="UTC"), pd.Timestamp("2021-06-30 23:00", tz="UTC"), freq="h")
    return tag(pd.DataFrame({"ts_utc": ts, "sum_open_interest": 1e5 * np.exp(np.cumsum(RNG.normal(0, 0.01, len(ts))))}), "hourly")


def liq():
    ts = pd.date_range(pd.Timestamp("2020-11-01", tz="UTC"), pd.Timestamp("2021-06-30", tz="UTC"), freq="D")
    return tag(pd.DataFrame({"ts_utc": ts, "value": RNG.lognormal(2, 1, len(ts))}), "daily")


def stable():
    ix = pd.date_range("2020-10-01", "2021-06-30", freq="D")
    return tag(pd.Series(1e10 * np.exp(np.cumsum(RNG.normal(0, 0.01, len(ix)))), index=ix), "daily")


def check_dates(used, cal, lag_days):
    """Every used row date must be <= D - lag_days."""
    u = pd.to_datetime(pd.Series(used)).dt.tz_localize(None) if getattr(pd.to_datetime(pd.Series(used)).dt, "tz", None) else pd.to_datetime(pd.Series(used))
    lim = pd.Series(cal - pd.Timedelta(days=lag_days))
    ok = u.isna() | (u.dt.normalize() <= lim)
    assert bool(ok.all()), f"row dated after D-{lag_days} used"


def perturb_after(fn_vote, series_mut, cal, d_idx):
    """Vote at day index d_idx before/after changing data dated after the allowed as-of date."""
    return fn_vote()[d_idx], fn_vote(series_mut)[d_idx]


class TestFundingDminus1(unittest.TestCase):
    def test_rows_and_zero_lag_fails(self):
        f = funding()
        vals, used = VT.funding_f7(f, CAL)
        check_dates(used, CAL, 1)
        # perturbing day D's prints does not change F7 at D (lag 1) ...
        D = CAL[100]
        g = f.copy(); g.loc[g["ts_utc"].dt.tz_localize(None).dt.normalize() == D, "funding_rate"] += 1.0
        self.assertEqual(VT.funding_f7(g, CAL)[0][100], vals[100])
        # ... and the same checks fail at lag 0
        v0, used0 = VT.funding_f7(f, CAL, lag_days=0)
        with self.assertRaises(AssertionError):
            check_dates(used0, CAL, 1)
        self.assertNotEqual(VT.funding_f7(g, CAL, lag_days=0)[0][100], v0[100])

    def test_config_lag_is_read_at_call_time(self):
        old = K.FUNDING_LAG_DAYS
        try:
            K.FUNDING_LAG_DAYS = 0
            _v, used = VT.funding_f7(funding(), CAL)
            with self.assertRaises(AssertionError):
                check_dates(used, CAL, 1)
        finally:
            K.FUNDING_LAG_DAYS = old
        self.assertEqual(K.FUNDING_LAG_DAYS, 1)


class TestOIDminus2(unittest.TestCase):
    def test_rows_and_zero_lag_fails(self):
        o = oi()
        drop, used = VT.oi_drop(o, CAL)
        check_dates(used, CAL, 2)
        D1 = CAL[100] - pd.Timedelta(days=1)
        d0, used0 = VT.oi_drop(o, CAL, lag_days=0)
        f = 100.0 if d0[100] == 1.0 else 0.01                # flip the zero-lag vote at day 100
        g = o.copy(); g.loc[g["ts_utc"].dt.tz_localize(None).dt.normalize() >= D1, "sum_open_interest"] *= f
        np.testing.assert_array_equal(VT.oi_drop(g, CAL)[0][:101], drop[:101])
        with self.assertRaises(AssertionError):
            check_dates(used0, CAL, 2)
        self.assertFalse(np.array_equal(VT.oi_drop(g, CAL, lag_days=0)[0][:101], d0[:101], equal_nan=True))

    def test_zero_oi_is_missing(self):
        o = oi()
        day = CAL[50] - pd.Timedelta(days=2)
        m = o["ts_utc"].dt.tz_localize(None).dt.normalize() == day
        o.loc[m, "sum_open_interest"] = 0.0
        drop, _ = VT.oi_drop(o, CAL)
        self.assertTrue(np.isnan(drop[50]))


class TestKrakenDminus1(unittest.TestCase):
    def test_rows_and_zero_lag_fails(self):
        l = liq()
        sp, used = VT.kraken_spike(l, CAL, zero_class={})
        check_dates(used, CAL, 1)
        D = CAL[100]
        g = l.copy(); g.loc[g["ts_utc"].dt.tz_localize(None).dt.normalize() >= D, "value"] = 1e9
        np.testing.assert_array_equal(VT.kraken_spike(g, CAL, zero_class={})[0][:101], sp[:101])
        s0, used0 = VT.kraken_spike(l, CAL, lag_days=0, zero_class={})
        with self.assertRaises(AssertionError):
            check_dates(used0, CAL, 1)
        self.assertNotEqual(VT.kraken_spike(g, CAL, lag_days=0, zero_class={})[0][100], s0[100])

    def test_median_uses_30_days_strictly_before(self):
        ts = pd.date_range(pd.Timestamp("2021-01-01", tz="UTC"), periods=40, freq="D")
        v = np.ones(40); v[35] = 3.0                         # exactly 3 x the prior median -> spike
        l = tag(pd.DataFrame({"ts_utc": ts, "value": v}), "daily")
        cal = pd.date_range("2021-01-01", periods=40, freq="D")
        sp, _ = VT.kraken_spike(l, cal, zero_class={})
        self.assertEqual(sp[36], 1.0)                        # decision D = day 36 reads value(35)
        self.assertTrue(np.isnan(sp[29]))                   # fewer than 30 prior days -> missing
        v2 = v.copy(); v2[5:35] = 1.0; v2[35] = 2.99
        l2 = tag(pd.DataFrame({"ts_utc": ts, "value": v2}), "daily")
        self.assertEqual(VT.kraken_spike(l2, cal, zero_class={})[0][36], 0.0)


class TestKrakenMedianExcludesAsofDay(unittest.TestCase):
    """Auditor memo 1a455f24 MUST 4: the 30-day median is over the 30 present days strictly before the as-of day d.
    Including d (searchsorted side='right' instead of 'left') changes the vote below and must fail."""

    def test_side_left_not_right(self):
        ts = pd.date_range(pd.Timestamp("2021-01-01", tz="UTC"), periods=40, freq="D")
        v = np.arange(1.0, 41.0)                       # strictly increasing; as-of day value 40 at index 39
        l = tag(pd.DataFrame({"ts_utc": ts, "value": v}), "daily")
        cal = pd.date_range("2021-01-01", periods=41, freq="D")
        k = 1.6
        sp, _ = VT.kraken_spike(l, cal, k=k, zero_class={})
        # decision D = cal[40] reads as-of day 39 (lag 1): prior 30 = values 10..39, median 24.5; 40 >= 1.6 x 24.5
        self.assertEqual(sp[40], 1.0)
        self.assertGreaterEqual(40.0, k * np.median(v[9:39])); self.assertLess(40.0, k * np.median(v[10:40]))
        src = inspect.getsource(VT.kraken_spike)
        self.assertIn('searchsorted(asof, side="left") - 1', src)


class TestKrakenZeroRule(unittest.TestCase):
    """Auditor bbba775e section 4: PRIMARY uses the 22 zeros as recorded (0); S-KZ treats them as missing."""

    def _series(self, zero_day):
        ts = pd.date_range(pd.Timestamp("2022-02-01", tz="UTC"), pd.Timestamp("2022-04-30", tz="UTC"), freq="D")
        v = np.full(len(ts), 1.0)
        j = ts.get_indexer([pd.Timestamp(zero_day, tz="UTC")])[0]
        v[j] = 0.0
        return tag(pd.DataFrame({"ts_utc": ts, "value": v}), "daily"), pd.date_range("2022-02-01", "2022-04-30", freq="D")

    def test_primary_as_recorded(self):
        l, cal = self._series("2022-04-09")
        sp, _ = VT.kraken_spike(l, cal)                      # config.KRAKEN_ZERO_CLASS (primary)
        i = cal.get_loc(pd.Timestamp("2022-04-10"))          # as-of day 2022-04-09 (lag 1)
        self.assertEqual(sp[i], 0.0)                         # a recorded 0 is a value: no spike, not missing
        self.assertTrue(all(c == "real_zero" for c in K.KRAKEN_ZERO_CLASS.values()))

    def test_sensitivity_missing_abstains(self):
        l, cal = self._series("2022-04-09")
        sp, _ = VT.kraken_spike(l, cal, zero_class=K.KRAKEN_ZERO_SENS_MISSING)
        i = cal.get_loc(pd.Timestamp("2022-04-10"))
        self.assertTrue(np.isnan(sp[i]))                     # abstains that day, nothing imputed
        self.assertFalse(np.isnan(sp[i + 1]))                # later medians skip the day

    def test_unlisted_zero_refuses(self):
        from wf_v1.inputs import PinError
        l, cal = self._series("2022-04-10")
        with self.assertRaises(PinError):
            VT.kraken_spike(l, cal)

    def test_dates_and_counts(self):
        self.assertEqual(len(K.KRAKEN_UNDETERMINED_ZEROS), 22)
        self.assertEqual(VT.kraken_zero_counts_by_year(K.KRAKEN_ZERO_SENS_MISSING), {"2022": 9, "2023": 10, "2024": 1, "2025": 2})
        self.assertIn("used as recorded", K.KRAKEN_ZERO_LABEL)


class TestStablecoinTminus2(unittest.TestCase):
    def test_asof_and_zero_lag_fails(self):
        s = stable()
        c4, asof = VT.c4_stable(s, CAL)
        check_dates(asof, CAL, 2)
        c0, asof0 = VT.c4_stable(s, CAL, lag_days=0)
        g = s.copy()
        f = 2.0 if c0[100] else 0.5                          # flip the zero-lag C4 at day 100
        g[g.index >= CAL[100] - pd.Timedelta(days=1)] *= f
        np.testing.assert_array_equal(VT.c4_stable(g, CAL)[0][:101], c4[:101])
        with self.assertRaises(AssertionError):
            check_dates(asof0, CAL, 2)
        self.assertFalse(np.array_equal(VT.c4_stable(g, CAL, lag_days=0)[0][:101], c0[:101]))


class TestE3Lag66h(unittest.TestCase):
    def setUp(self):
        idx = pd.date_range(pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2021-06-30 23:00", tz="UTC"), freq="h")
        x = np.arange(len(idx))
        self.prem = tag(pd.Series(0.002 * np.sin(x / 300) + RNG.normal(0, 3e-4, len(idx)), index=idx), "hourly")

    def check(self, used, cal, lag_h):
        dec = cal + pd.Timedelta(days=1)
        u = pd.to_datetime(pd.Series(used))
        lim = pd.Series(dec - pd.Timedelta(hours=1 + lag_h))
        assert bool((u.isna() | (u <= lim)).all()), "E3 bar closing after D+1 00:00 - lag used"

    def test_lag_and_zero_lag_fails(self):
        v, used = VT.e3_daily(self.prem, CAL)
        self.check(used, CAL, 66)
        self.assertEqual(K.E3_LAG_H, 66)
        v0, used0 = VT.e3_daily(self.prem, CAL, lag_h=0)
        with self.assertRaises(AssertionError):
            self.check(used0, CAL, 66)

    def test_future_hours_do_not_move_vote(self):
        v, _ = VT.e3_daily(self.prem, CAL)
        D = 120
        cut = (CAL[D] + pd.Timedelta(days=1)).tz_localize("UTC") - pd.Timedelta(hours=67)
        g = self.prem.copy(); g[g.index > cut] = -0.05
        g.attrs["timeframe"] = "hourly"
        self.assertEqual(VT.e3_daily(g, CAL)[0][D], v[D])


if __name__ == "__main__":
    unittest.main()
