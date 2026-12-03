"""Tests for day-clustered weather inference, OTA gap stability and lever scorecard.
All on synthetic data with a known answer, so they run anywhere without the raw CSV.
Run:  python -m unittest tests.test_robustness
"""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import contextlib, io, os, sys, unittest
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from staylens.weather import impact as wc
from staylens.analysis import robustness as robust, scorecard as score


def days_frame(seed, shock_sd, true_effect, per_day=15, days=366):
    """One city, one row per booking. Weather is a day-level flag; cancellations get an optional day-level shock
    that is unrelated to the flag (so with shock_sd > 0 and true_effect = 0 any 'effect' is spurious)."""
    rng = np.random.default_rng(seed)
    d = pd.date_range('2024-01-01', periods=days)
    heavy = rng.random(days) < 0.10
    p_day = np.clip(0.20 + true_effect * heavy + rng.normal(0, shock_sd, days), 0.02, 0.95)
    rows = [(d[i], bool(heavy[i]), int(rng.random() < p_day[i])) for i in range(days) for _ in range(per_day)]
    df = pd.DataFrame(rows, columns=['checkin_date', 'heavy_rain', 'cancel'])
    df['property_city'] = 'Goa'; df['month'] = df.checkin_date.dt.month
    return df


class TestClusterRobustWeather(unittest.TestCase):
    def test_day_level_shocks_widen_the_interval(self):
        # shock_sd 0.2 with 15 bookings a day gives an intra-day correlation near 0.2, a design effect near 3.8 and so an
        # interval about 1.9 times wider (over 8 seeds the ratio ranged 1.54 to 1.91); the naive interval ignores all of that
        d = days_frame(1, shock_sd=0.20, true_effect=0.0)
        r = wc.cluster_robustness(d, n_boot=600).iloc[0]
        self.assertGreater(r.ci_width_ratio, 1.4)

    def test_independent_bookings_give_about_the_same_interval(self):
        d = days_frame(2, shock_sd=0.0, true_effect=0.0)
        r = wc.cluster_robustness(d, n_boot=600).iloc[0]
        self.assertTrue(0.75 < r.ci_width_ratio < 1.3, r.ci_width_ratio)

    def test_a_real_day_level_effect_survives(self):
        d = days_frame(3, shock_sd=0.0, true_effect=0.20)
        r = wc.cluster_robustness(d, n_boot=600).iloc[0]
        self.assertTrue(r.survives); self.assertGreater(r.boot_lo_pp, 0)

    def test_no_effect_does_not_survive(self):
        d = days_frame(4, shock_sd=0.12, true_effect=0.0)
        self.assertFalse(wc.cluster_robustness(d, n_boot=600).iloc[0].survives)

    def test_point_estimate_matches_the_plain_risk_difference(self):
        d = days_frame(5, shock_sd=0.05, true_effect=0.10)
        e, r = d[d.heavy_rain], d[~d.heavy_rain]
        want = (e.cancel.mean() - r.cancel.mean()) * 100
        got = wc.cluster_bootstrap_rd(d, n_boot=200)['rd_pp']
        self.assertAlmostEqual(got, want, places=8)

    def test_cluster_robust_se_close_to_naive_when_independent(self):
        d = days_frame(6, shock_sd=0.0, true_effect=0.10)
        X = wc.design(d, 'heavy_rain', False); b, se, _ = wc.logit_fit(X.values, d.cancel.values)
        v = wc.logit_cluster_vcov(X.values, d.cancel.values, b, d.checkin_date.astype(str))
        k = X.columns.get_loc('heavy_rain') + 1
        self.assertTrue(0.8 < np.sqrt(v[k, k]) / se[k] < 1.25)


def channel_frame(seed, ota_gap_h1, ota_gap_h2, n_per_cell=600, cities=('Goa', 'Pune', 'Kochi')):
    """Long-lead (60 day) bookings for OTA and Direct. Direct cancels at 18%; OTA at 18% + gap, with a separate gap per half-year."""
    rng = np.random.default_rng(seed); rows = []
    for half, gap in [(1, ota_gap_h1), (2, ota_gap_h2)]:
        for ch, p in [('OTA', 0.18 + gap), ('Direct Website', 0.18)]:
            for c in cities:
                m = rng.integers(1, 7, n_per_cell) + (6 if half == 2 else 0)
                y = rng.random(n_per_cell) < p
                rows += [(c, ch, mm, 60, 'Cancelled' if yy else 'Completed') for mm, yy in zip(m, y)]
    df = pd.DataFrame(rows, columns=['property_city', 'booking_channel', 'month', 'lead_days', 'booking_status'])
    df['valid_strict'] = True; df['checkin_date'] = pd.to_datetime('2024-' + df.month.astype(str).str.zfill(2) + '-15')
    return df


class TestOtaGapStability(unittest.TestCase):
    def test_gap_row_matches_hand_calculation(self):
        d = pd.DataFrame({'booking_channel': ['OTA'] * 10 + ['Direct Website'] * 10,
                          'cancel': [1] * 4 + [0] * 6 + [1] * 2 + [0] * 8})
        r = robust.gap_row(d, 'toy')
        self.assertEqual((r['n_ota'], r['k_ota'], r['n_direct'], r['k_direct']), (10, 4, 10, 2))
        self.assertAlmostEqual(r['gap_pp'], 20.0)

    def test_stable_gap_holds_in_every_stratum(self):
        a = robust.prepare(channel_frame(1, 0.08, 0.08))
        tab, summ = robust.stability(a)
        self.assertTrue(summ['holds'], summ)
        self.assertTrue((tab.loc[tab.stratum.isin(['All', 'Check-in Jan-Jun', 'Check-in Jul-Dec']), 'gap_pp'] > 0).all())

    def test_a_gap_that_exists_in_one_half_only_is_flagged(self):
        a = robust.prepare(channel_frame(2, 0.12, -0.01))
        _, summ = robust.stability(a)
        self.assertFalse(summ['holds'])
        self.assertIn('Check-in Jul-Dec', summ['failed'])

    def test_gap_stable_across_months_is_not_flagged_by_interaction_test(self):
        a = robust.prepare(channel_frame(3, 0.08, 0.08))
        self.assertGreater(robust.month_interaction_p(a), 0.05)

    def test_gap_that_grows_across_the_year_is_flagged_by_interaction_test(self):
        a = robust.prepare(channel_frame(4, 0.02, 0.20))
        self.assertLess(robust.month_interaction_p(a), 0.01)

    def test_monthly_table_has_twelve_rows_and_baseline_direct_share(self):
        a = robust.prepare(channel_frame(5, 0.08, 0.08))
        m = robust.monthly_gap(a)
        self.assertEqual(len(m), 12)
        self.assertTrue(((m.direct_share_of_long > 0) & (m.direct_share_of_long < 1)).all())


class TestRobustnessScriptEndToEnd(unittest.TestCase):
    def test_main_writes_three_tables_and_a_verdict(self):
        import tempfile
        a = channel_frame(7, 0.08, 0.08)
        a['customer_loyalty_tier'] = 'None'; a.loc[:2, 'customer_loyalty_tier'] = ['Silver', 'Gold', 'Platinum']
        with tempfile.TemporaryDirectory() as tmp:
            csv = os.path.join(tmp, 'clean.csv'); a.to_csv(csv, index=False)
            old_root = robust.ROOT
            robust.ROOT = tmp
            try:
                old_argv, sys.argv = sys.argv, ['robustness.py', csv]
                with contextlib.redirect_stdout(io.StringIO()): robust.main()
            finally:
                sys.argv, robust.ROOT = old_argv, old_root
            tabs = os.path.join(tmp, 'results', 'tables')
            for f in ['q5_ota_gap_stability.csv', 'q5_ota_gap_monthly.csv', 'q5_ota_gap_summary.csv']:
                self.assertTrue(os.path.exists(os.path.join(tabs, f)), f)
            summ = pd.read_csv(os.path.join(tabs, 'q5_ota_gap_summary.csv')).set_index('metric').value
            self.assertEqual(str(summ['holds']), 'True'); self.assertIn('replicates', summ['verdict'])


class TestLeverScorecard(unittest.TestCase):
    ROAD = pd.DataFrame({'lever': ['L1  A', 'L2  B', 'L3  C', 'L4  D'], 'n': [1264, 180, 2167, 3753],
                         'rate': [.27, .42, .21, .19], 'benchmark_rate': [.19, .195, .19, .15], 'pp_mid': [.45, .18, .22, .72]})

    def test_weights_sum_to_one(self):
        for w in score.WEIGHT_SETS.values(): self.assertAlmostEqual(sum(w.values()), 1.0)

    def test_impact_score_is_proportional_and_capped_at_five(self):
        s = score.impact_score([.45, .18, .22, .72])
        self.assertAlmostEqual(s.max(), 5.0); self.assertTrue((s >= 1).all())

    def test_ranking_changes_with_weights_as_documented(self):
        sc = score.build(self.ROAD).set_index('key')
        self.assertEqual(sc.loc['L1', 'rank_base'], 1)
        self.assertEqual(sc.loc['L4', 'rank_impact_only'], 1)

    def test_missing_judgment_is_an_error(self):
        bad = self.ROAD.copy(); bad.loc[0, 'lever'] = 'L9  X'
        with self.assertRaises(AssertionError): score.build(bad)

    def test_committed_roadmap_still_ranks_l1_first(self):
        path = os.path.join(ROOT, 'results', 'tables', 'q4_roadmap.csv')
        if not os.path.exists(path): self.skipTest('results/ not present')
        self.assertEqual(score.build(pd.read_csv(path)).iloc[0].key, 'L1')


if __name__ == '__main__':
    unittest.main(verbosity=2)
