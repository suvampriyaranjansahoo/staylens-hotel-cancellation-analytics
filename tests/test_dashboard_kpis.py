"""Dashboard aggregation helpers (pure pandas; no Streamlit needed) and the p-chart monitor prototype."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import ast, os, sys, unittest
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from staylens.dashboard import kpis   # noqa: E402
import monitor_check as mon      # noqa: E402


def frame(n_cancel, n_ok, city='Goa', channel='OTA', lead=45, month=7, valid=True):
    rows = [dict(booking_status='Cancelled', property_city=city, booking_channel=channel, lead_days=lead,
                 checkin_date=f'2024-{month:02d}-10', valid_strict=valid)] * n_cancel
    rows += [dict(booking_status='Completed', property_city=city, booking_channel=channel, lead_days=lead,
                  checkin_date=f'2024-{month:02d}-10', valid_strict=valid)] * n_ok
    return pd.DataFrame(rows)


class TestKpis(unittest.TestCase):
    def test_wilson_matches_known_value_and_stays_in_bounds(self):
        lo, hi = kpis.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3); self.assertAlmostEqual(hi, 0.5962, places=3)
        lo0, hi0 = kpis.wilson(0, 40)
        self.assertEqual(lo0, 0.0)                       # clamped: float noise must not give a negative bound
        self.assertLess(hi0, 0.2)
        self.assertTrue(all(map(lambda x: x != x, kpis.wilson(0, 0))))   # NaN for empty

    def test_prepare_keeps_strict_rows_only_and_bins_lead_time(self):
        raw = pd.concat([frame(2, 8), frame(5, 5, valid=False), frame(1, 1, lead=7), frame(1, 1, lead=41)], ignore_index=True)
        d = kpis.prepare(raw)
        self.assertEqual(len(d), 10 + 2 + 2)
        self.assertEqual(set(d.lead_band), {'41-90', '0-7'})
        self.assertEqual(int(d.cancel.sum()), 2 + 1 + 1)

    def test_headline_and_rate_table(self):
        d = kpis.prepare(pd.concat([frame(30, 70, channel='OTA'), frame(10, 90, channel='Direct Website')], ignore_index=True))
        h = kpis.headline(d)
        self.assertEqual((h['n'], h['cancels']), (200, 40)); self.assertAlmostEqual(h['rate'], 0.2)
        t = kpis.rate_table(d, 'booking_channel').set_index('booking_channel')
        self.assertAlmostEqual(t.loc['OTA', 'rate'], 0.30); self.assertAlmostEqual(t.loc['Direct Website', 'rate'], 0.10)
        self.assertEqual(int(t.cancels.sum()), 40)

    def test_filters_combine_with_and(self):
        d = kpis.prepare(pd.concat([frame(3, 7, city='Goa', month=7), frame(3, 7, city='Pune', month=7),
                                    frame(3, 7, city='Goa', month=1)], ignore_index=True))
        self.assertEqual(len(kpis.apply_filters(d, cities=['Goa'])), 20)
        self.assertEqual(len(kpis.apply_filters(d, cities=['Goa'], months=[7])), 10)
        self.assertEqual(len(kpis.apply_filters(d)), 30)

    def test_thin_flag(self):
        d = kpis.prepare(frame(2, 10))
        self.assertTrue(bool(kpis.rate_table(d, 'booking_channel').thin.iloc[0]))

    @unittest.skipUnless(os.path.exists(kpis.CLEAN), 'needs results/data/hotel_bookings_clean.csv (run make quality)')
    def test_real_data_headline_matches_dq_log(self):
        d = kpis.load()
        log = pd.read_csv(os.path.join(ROOT, 'results', 'data', 'data_quality_log.csv'))
        excluded = int(log.loc[log.check.str.startswith('Rows failing any of DQ1/DQ2/DQ3'), 'rows'].iloc[0])
        total = len(pd.read_csv(kpis.CLEAN, usecols=['booking_id']))
        self.assertEqual(len(d), total - excluded)

    def test_app_is_valid_python(self):
        with open(os.path.join(ROOT, 'src', 'staylens', 'dashboard', 'app.py'), encoding='utf-8') as f:
            ast.parse(f.read())


class TestMonitor(unittest.TestCase):
    def week(self, start, n, cancels):
        days = pd.date_range(start, periods=7)
        rows = []
        for i in range(n):
            rows.append(dict(checkin_date=days[i % 7], cancel=1 if i < cancels else 0))
        return pd.DataFrame(rows)

    def test_spike_week_is_flagged_above_and_flat_weeks_are_not(self):
        d = pd.concat([self.week(f'2024-01-{1 + 7 * i:02d}', 200, 40) for i in range(4)] + [self.week('2024-01-29', 200, 80)], ignore_index=True)
        d['checkin_date'] = pd.to_datetime(d['checkin_date'])
        cc = mon.control_chart(d, baseline=0.2)
        self.assertEqual(list(cc.flag[:4]), ['within'] * 4)
        self.assertEqual(cc.flag.iloc[4], 'above')

    def test_small_weeks_are_thin_and_limits_are_bounded(self):
        d = self.week('2024-02-05', 10, 9); d['checkin_date'] = pd.to_datetime(d['checkin_date'])
        cc = mon.control_chart(d, baseline=0.2)
        self.assertEqual(cc.flag.iloc[0], 'thin')
        self.assertTrue((cc.lcl >= 0).all() and (cc.ucl <= 1).all())


if __name__ == '__main__':
    unittest.main()
