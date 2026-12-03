"""
Offline tests for the weather pipeline. No internet needed: the HTTP layer is replaced with fakes.
Run:  python -m unittest discover -s tests -v
Proves: success path, timeout, HTTP errors, malformed JSON, null values, cache use, merge correctness, flag logic.
"""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import contextlib, io, os, tempfile, unittest
from unittest import mock
import numpy as np
import pandas as pd
import requests
from staylens.weather import impact as wc


def payload(days=366, rain=None, tmax=None, start='2024-01-01'):
    t = pd.date_range(start, periods=days)
    return {'daily': {'time': [d.strftime('%Y-%m-%d') for d in t],
                      'precipitation_sum': rain if rain is not None else [1.0] * days,
                      'temperature_2m_max': tmax if tmax is not None else [30.0] * days}}


class FakeResp:
    def __init__(self, status=200, body=None, text='', json_error=False):
        self.status_code, self._body, self.text, self._je = status, body, text, json_error
    def json(self):
        if self._je: raise ValueError('not json')
        return self._body


class FakeSession:
    def __init__(self, behaviour): self.behaviour, self.calls = behaviour, 0
    def get(self, url, params=None, timeout=None):
        self.calls += 1; self.params = params; self.timeout = timeout
        if isinstance(self.behaviour, Exception): raise self.behaviour
        return self.behaviour


class TestFetch(unittest.TestCase):
    def test_success_returns_payload_and_sends_required_params(self):
        s = FakeSession(FakeResp(200, payload())); p, err = wc.fetch_city(s, 'Goa', 15.49, 73.83)
        self.assertIsNone(err); self.assertIn('daily', p)
        self.assertEqual(s.params['timezone'], 'Asia/Kolkata')            # Open-Meteo requires it with `daily`
        self.assertEqual(s.params['daily'], 'precipitation_sum,temperature_2m_max')
        self.assertEqual(s.calls, 1); self.assertEqual(s.timeout, wc.TIMEOUT)

    def test_timeout_does_not_crash(self):
        p, err = wc.fetch_city(FakeSession(requests.exceptions.ReadTimeout()), 'Goa', 15.49, 73.83)
        self.assertIsNone(p); self.assertEqual(err, 'timed out')

    def test_connection_error_does_not_crash(self):
        p, err = wc.fetch_city(FakeSession(requests.exceptions.ConnectionError('no network')), 'Goa', 15.49, 73.83)
        self.assertIsNone(p); self.assertIn('ConnectionError', err)

    def test_http_400_reports_api_reason(self):
        p, err = wc.fetch_city(FakeSession(FakeResp(400, {'error': True, 'reason': 'Parameter timezone is required'})), 'Goa', 15.49, 73.83)
        self.assertIsNone(p); self.assertIn('400', err); self.assertIn('timezone', err)

    def test_http_500_does_not_crash(self):
        p, err = wc.fetch_city(FakeSession(FakeResp(500, None, text='server down', json_error=True)), 'Goa', 15.49, 73.83)
        self.assertIsNone(p); self.assertIn('500', err)

    def test_invalid_json_does_not_crash(self):
        p, err = wc.fetch_city(FakeSession(FakeResp(200, None, json_error=True)), 'Goa', 15.49, 73.83)
        self.assertIsNone(p); self.assertIn('ValueError', err)


class TestParse(unittest.TestCase):
    def test_null_values_become_nan(self):
        rain = [1.0] * 366; rain[10] = None; tmax = [30.0] * 366; tmax[20] = None
        w = wc.parse_daily(payload(rain=rain, tmax=tmax), wc.START, wc.END)
        self.assertEqual(len(w), 366); self.assertTrue(np.isnan(w.precip_mm[10])); self.assertTrue(np.isnan(w.tmax_c[20]))

    def test_dates_are_midnight_timestamps(self):
        w = wc.parse_daily(payload(), wc.START, wc.END)
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(w.checkin_date)); self.assertTrue((w.checkin_date == w.checkin_date.dt.normalize()).all())

    def test_missing_daily_block_raises_value_error(self):
        with self.assertRaises(ValueError): wc.parse_daily({'hourly': {}}, wc.START, wc.END)

    def test_api_error_payload_raises_value_error(self):
        with self.assertRaises(ValueError): wc.parse_daily({'error': True, 'reason': 'x'}, wc.START, wc.END)

    def test_length_mismatch_raises_value_error(self):
        p = payload(); p['daily']['precipitation_sum'] = [1.0] * 5
        with self.assertRaises(ValueError): wc.parse_daily(p, wc.START, wc.END)


class TestCache(unittest.TestCase):
    def test_second_call_uses_cache_not_api(self):
        with tempfile.TemporaryDirectory() as d:
            s = FakeSession(FakeResp(200, payload()))
            w1 = wc.get_city_weather(s, 'Goa', 15.49, 73.83, d); w2 = wc.get_city_weather(s, 'Goa', 15.49, 73.83, d)
            self.assertEqual(s.calls, 1); pd.testing.assert_frame_equal(w1, w2)

    def test_stale_cache_used_when_refresh_fails(self):
        with tempfile.TemporaryDirectory() as d:
            wc.get_city_weather(FakeSession(FakeResp(200, payload())), 'Goa', 15.49, 73.83, d)
            w = wc.get_city_weather(FakeSession(requests.exceptions.ReadTimeout()), 'Goa', 15.49, 73.83, d, refresh=True)
            self.assertIsNotNone(w); self.assertEqual(len(w), 366)

    def test_failed_fetch_without_cache_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(wc.get_city_weather(FakeSession(requests.exceptions.ConnectionError()), 'Goa', 15.49, 73.83, d))

    def test_offline_never_calls_api(self):
        with tempfile.TemporaryDirectory() as d:
            s = FakeSession(FakeResp(200, payload())); self.assertIsNone(wc.get_city_weather(s, 'Goa', 15.49, 73.83, d, offline=True)); self.assertEqual(s.calls, 0)


def bookings(rows):
    b = pd.DataFrame(rows, columns=['property_city', 'checkin_date', 'cancel'])
    b['checkin_date'] = pd.to_datetime(b.checkin_date).dt.normalize(); b['noshow'] = 0; b['month'] = b.checkin_date.dt.month; return b


class TestMerge(unittest.TestCase):
    def setUp(self):
        rain = [0.0] * 366; rain[(pd.Timestamp('2024-07-10') - pd.Timestamp('2024-01-01')).days] = 80.0     # one very wet Goa day
        self.w = pd.concat([wc.parse_daily(payload(rain=rain), wc.START, wc.END).assign(property_city='Goa'),
                            wc.parse_daily(payload(), wc.START, wc.END).assign(property_city='Manali')], ignore_index=True)

    def test_row_count_preserved_and_values_land_on_the_right_day(self):
        b = bookings([('Goa', '2024-07-10', 1), ('Goa', '2024-07-10', 0), ('Goa', '2024-07-11', 0), ('Manali', '2024-07-10', 0)])
        m = wc.merge_weather(b, self.w)
        self.assertEqual(len(m), 4)
        self.assertEqual(m.precip_mm.tolist(), [80.0, 80.0, 0.0, 1.0])       # same date, different city -> different weather

    def test_date_with_time_part_would_miss_without_normalising(self):
        b = bookings([('Goa', '2024-07-10', 1)]); b['checkin_date'] = b.checkin_date + pd.Timedelta(hours=5)
        self.assertTrue(wc.merge_weather(b, self.w).precip_mm.isna().all())   # documents WHY the loader normalises the key
        b['checkin_date'] = b.checkin_date.dt.normalize(); self.assertFalse(wc.merge_weather(b, self.w).precip_mm.isna().any())

    def test_unmatched_city_stays_nan_not_dropped(self):
        b = bookings([('Goa', '2024-07-10', 1), ('Manali', '2024-07-10', 0)]); m = wc.merge_weather(b, self.w[self.w.property_city == 'Goa'])
        self.assertEqual(len(m), 2); self.assertTrue(m.precip_mm.isna().tolist() == [False, True])

    def test_duplicate_weather_keys_are_rejected(self):
        b = bookings([('Goa', '2024-07-10', 1)])
        with self.assertRaises(Exception): wc.merge_weather(b, pd.concat([self.w, self.w.iloc[:1]]))


class TestFlags(unittest.TestCase):
    def test_thresholds_are_per_city_and_use_the_full_year(self):
        goa_rain = list(np.linspace(0, 100, 366)); manali_rain = list(np.linspace(0, 10, 366))
        w = pd.concat([wc.parse_daily(payload(rain=goa_rain), wc.START, wc.END).assign(property_city='Goa'),
                       wc.parse_daily(payload(rain=manali_rain), wc.START, wc.END).assign(property_city='Manali')], ignore_index=True)
        b = bookings([('Goa', '2024-12-30', 0), ('Manali', '2024-12-30', 0), ('Goa', '2024-01-02', 0)])
        m, thr = wc.add_flags(wc.merge_weather(b, w), w)
        self.assertGreater(thr['Goa']['rain'], thr['Manali']['rain'])
        self.assertEqual(m.heavy_rain.tolist(), [True, True, False])           # 10 mm is heavy for Manali, not a Goa threshold

    def test_flags_are_missing_not_false_when_weather_missing(self):
        w = wc.parse_daily(payload(), wc.START, wc.END).assign(property_city='Goa')
        m, _ = wc.add_flags(wc.merge_weather(bookings([('Goa', '2024-03-03', 0), ('Manali', '2024-03-03', 0)]), w), w)
        self.assertFalse(pd.isna(m.heavy_rain.iloc[0])); self.assertTrue(pd.isna(m.heavy_rain.iloc[1]))

    def test_city_coordinates_are_inside_india_and_not_swapped(self):
        for city, (lat, lon) in wc.CITIES.items():
            self.assertTrue(6 < lat < 37, city); self.assertTrue(68 < lon < 98, city)


class TestStats(unittest.TestCase):
    def test_newcombe_ci_contains_point_and_wilson_is_sane(self):
        d, lo, hi = wc.newcombe_rd(30, 100, 20, 100); self.assertLess(lo, d); self.assertGreater(hi, d); self.assertAlmostEqual(d, 0.10)
        l, u = wc.wilson(10, 100); self.assertTrue(0.05 < l < 0.10 < u < 0.18)

    def test_holm_is_monotone_and_capped(self):
        adj = wc.holm(np.array([0.01, 0.04, 0.03])); self.assertTrue((adj <= 1).all()); self.assertAlmostEqual(adj[0], 0.03)

    def test_logit_recovers_a_known_effect(self):
        rng = np.random.default_rng(0); x = rng.integers(0, 2, 6000); p = 1 / (1 + np.exp(-(-1.0 + 1.0 * x))); y = rng.random(6000) < p
        b, se, _ = wc.logit_fit(x.reshape(-1, 1), y); self.assertAlmostEqual(b[1], 1.0, delta=0.15)


def make_fixture_csv(path, seed=7):
    """Small SYNTHETIC bookings file (test data only, not real) so the end-to-end tests run without the raw dataset."""
    rng = np.random.default_rng(seed); rows = []
    cities = ['Goa'] * 5 + ['Manali'] * 3 + ['Pune']
    for i in range(500):
        checkin = pd.Timestamp('2024-01-01') + pd.Timedelta(days=int(rng.integers(0, 366)))
        nights = int(rng.integers(1, 5))
        rows.append(dict(booking_id=100000 + i, customer_signup_date='2023-01-01', booking_date=(checkin - pd.Timedelta(days=15)).strftime('%Y-%m-%d'),
                         checkin_date=checkin.strftime('%Y-%m-%d'), checkout_date=(checkin + pd.Timedelta(days=nights)).strftime('%Y-%m-%d'),
                         num_rooms=int(rng.integers(1, 3)), property_city=cities[i % len(cities)],
                         booking_status=str(rng.choice(['Completed', 'Cancelled', 'No-Show'], p=[0.78, 0.19, 0.03])), customer_loyalty_tier='None'))
    rows[0]['checkout_date'] = rows[0]['checkin_date']          # one invalid stay (rule DQ1) must be excluded
    pd.DataFrame(rows).to_csv(path, index=False)


class TestEndToEnd(unittest.TestCase):
    """Whole pipeline with the fake HTTP layer. Uses a synthetic fixture by default; set HOTEL_CSV to use the real bookings file."""
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        real = os.environ.get('HOTEL_CSV')
        if real and os.path.exists(real): cls.csv = real
        else:
            cls.csv = os.path.join(cls._tmp.name, 'fixture.csv'); make_fixture_csv(cls.csv)
        with contextlib.redirect_stdout(io.StringIO()): cls.expected_rows = len(wc.load_bookings(cls.csv)[0])

    @classmethod
    def tearDownClass(cls): cls._tmp.cleanup()

    @staticmethod
    def manali_times_out():
        real = wc.MockSession.get
        def get(self, url, params=None, timeout=None):
            if abs(params['latitude'] - 32.24) < 1: raise requests.exceptions.ReadTimeout()
            return real(self, url, params, timeout)
        return get

    def test_happy_path_writes_all_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wc.main(['--csv', self.csv, '--mock', '--out', d]), 0)
            for f in ['bookings_with_weather.csv', 'weather_daily.csv', 'results.csv', 'dose_response.csv', 'cluster_robustness.csv', 'insight_draft.md', 'fig01_weather-vs-cancellations.png']:
                self.assertTrue(os.path.exists(os.path.join(d, f)), f)
            m = pd.read_csv(os.path.join(d, 'bookings_with_weather.csv')); self.assertEqual(len(m), self.expected_rows); self.assertTrue(m.precip_mm.notna().all())

    def test_one_city_failing_with_no_cache_continues_with_the_other(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(wc.MockSession, 'get', self.manali_times_out()):
            self.assertEqual(wc.main(['--csv', self.csv, '--mock', '--out', d]), 0)
            m = pd.read_csv(os.path.join(d, 'bookings_with_weather.csv'))
            self.assertEqual(len(m), self.expected_rows)                          # no booking is lost
            self.assertTrue(m[m.property_city == 'Manali'].precip_mm.isna().all()); self.assertTrue(m[m.property_city == 'Goa'].precip_mm.notna().all())

    def test_failed_refresh_falls_back_to_the_stale_cache(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wc.main(['--csv', self.csv, '--mock', '--out', d]), 0)          # fills the cache
            with mock.patch.object(wc.MockSession, 'get', self.manali_times_out()):
                self.assertEqual(wc.main(['--csv', self.csv, '--mock', '--out', d]), 0)
                self.assertTrue(pd.read_csv(os.path.join(d, 'bookings_with_weather.csv')).precip_mm.notna().all())

    def test_every_city_failing_with_no_cache_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(wc.MockSession, 'get', side_effect=requests.exceptions.ConnectionError()):
            self.assertEqual(wc.main(['--csv', self.csv, '--mock', '--out', d]), 2)           # exit code 2, no traceback


if __name__ == '__main__':
    unittest.main(verbosity=2)
