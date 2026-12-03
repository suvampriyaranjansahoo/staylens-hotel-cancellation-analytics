"""Unit tests for src/staylens/analysis/data_quality.py on tiny hand-built frames (no raw CSV needed)."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import importlib, os, unittest
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
dq = importlib.import_module('staylens.analysis.data_quality')


def row(i, **kw):
    r = dict(booking_id=i, customer_id=1, customer_name='C1', customer_segment='Individual', customer_signup_date='2023-01-01',
             customer_home_city='Pune', customer_loyalty_tier='None', property_id=1, property_name='P1', property_city='Goa',
             property_star_rating=4, property_type='Premium', property_total_rooms=50, booking_date='2024-03-01',
             checkin_date='2024-03-20', checkout_date='2024-03-22', room_type='Standard', num_rooms=1, nights=2,
             booking_channel='OTA', adr=1000.0, discount_amount=0.0, coupon_code=None, total_amount=2000.0,
             payment_method='UPI', booking_status='Completed', review_rating=None, review_date=None)
    r.update(kw)
    return r


def frame(*rows):
    d = pd.DataFrame(list(rows))[dq.COLUMNS]
    for c in dq.DATES:
        d[c] = pd.to_datetime(d[c])
    for c in ('review_rating',):
        d[c] = pd.to_numeric(d[c])
    return d


class TestContract(unittest.TestCase):
    def test_valid_frame_passes(self):
        d = frame(row(1), row(2, booking_status='Cancelled'))
        self.assertIs(dq.validate_schema(d, expected_rows=2), d)

    def test_every_violation_is_reported_together(self):
        d = frame(row(1, booking_status='Pending', booking_channel='Carrier Pigeon', adr=-5.0, num_rooms=-1), row(2))
        with self.assertRaises(dq.SchemaError) as cm:
            dq.validate_schema(d, expected_rows=2)
        msg = str(cm.exception)
        for fragment in ('booking_status', 'booking_channel', 'adr', 'num_rooms'):
            self.assertIn(fragment, msg)

    def test_wrong_row_count_and_missing_column_fail(self):
        d = frame(row(1))
        with self.assertRaisesRegex(dq.SchemaError, 'expected 12000 rows'):
            dq.validate_schema(d)
        with self.assertRaisesRegex(dq.SchemaError, 'columns differ'):
            dq.validate_schema(d.drop(columns=['nights']), expected_rows=1)

    def test_nulls_and_half_present_reviews_fail(self):
        d = frame(row(1, customer_name=None), row(2, review_rating=4.0, review_date=None))
        with self.assertRaises(dq.SchemaError) as cm:
            dq.validate_schema(d, expected_rows=2)
        self.assertIn('customer_name', str(cm.exception)); self.assertIn('present together', str(cm.exception))

    def test_load_raw_keeps_the_text_None_as_a_loyalty_tier(self):
        import tempfile
        d = frame(row(1)).assign(customer_loyalty_tier='None')
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'x.csv'); d.to_csv(p, index=False)
            got = dq.load_raw(p)
        self.assertEqual(got.customer_loyalty_tier.iloc[0], 'None')      # DQ7: not NaN
        self.assertTrue(got.coupon_code.isna().all())

    def test_load_raw_rejects_a_bad_date(self):
        import tempfile
        d = frame(row(1)).assign(checkin_date='2024-13-45')
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'x.csv'); d.astype(object).to_csv(p, index=False)
            with self.assertRaises(Exception):
                dq.load_raw(p)


class TestFlags(unittest.TestCase):
    def setUp(self):
        self.d = dq.add_flags(frame(
            row(1),                                                              # clean
            row(2, checkout_date='2024-03-20', nights=0),                        # DQ1 same-day
            row(3, checkout_date='2024-03-18'),                                  # DQ1 reversed
            row(4, booking_date='2022-12-01', checkin_date='2023-02-01', checkout_date='2023-02-03'),   # DQ2
            row(5, num_rooms=0, total_amount=0.0),                               # DQ3
            row(6, customer_segment='Corporate', booking_status='Cancelled', review_rating=8.0, review_date='2024-04-01'),   # DQ5 + DQ6
        ))

    def test_each_rule_flags_exactly_its_rows(self):
        self.assertEqual(self.d.f_invalid_stay.tolist(), [False, True, True, False, False, False])
        self.assertEqual(self.d.f_book_pre_signup.tolist(), [False, False, False, True, False, False])
        self.assertEqual(self.d.f_zero_rooms.tolist(), [False, False, False, False, True, False])
        self.assertEqual(self.d.f_review_on_cxl.tolist(), [False] * 5 + [True])

    def test_populations(self):
        self.assertEqual(self.d.valid_core.tolist(), [True, False, False, True, False, True])       # DQ1 + DQ3 out
        self.assertEqual(self.d.valid_strict.tolist(), [True, False, False, False, False, True])    # DQ2 also out

    def test_corporate_rating_is_normalised_to_five_points(self):
        r = self.d.iloc[5]
        self.assertEqual(r.rating_scale, 10); self.assertAlmostEqual(r.rating_norm_5, 4.0)

    def test_lead_days_and_coupon(self):
        self.assertEqual(int(self.d.lead_days.iloc[0]), 19)
        d = dq.add_flags(frame(row(1, coupon_code='NONE'), row(2, coupon_code=None), row(3, coupon_code='SAVE10', discount_amount=100.0, total_amount=1900.0)))
        self.assertEqual(d.coupon_used.tolist(), [False, False, True])

    def test_input_is_not_modified(self):
        d = frame(row(1)); cols = list(d.columns); dq.add_flags(d)
        self.assertEqual(list(d.columns), cols)

    def test_integrity_identities_and_log(self):
        price_bad, nights_bad = dq.integrity_checks(self.d)
        self.assertEqual(price_bad.tolist(), [False, True, False, False, False, False])  # only nights=0 breaks adr*nights*rooms-discount; zero rooms with total 0 still balances
        self.assertEqual(nights_bad.tolist(), [False, False, True, False, False, False])   # row 2: nights 0 == same-day stay, consistent; row 3 is not
        log = dq.build_log(self.d, price_bad, nights_bad).set_index('check').rows
        self.assertEqual(log['DQ1 invalid stay (checkout <= checkin)'], 2)
        self.assertEqual(log['DQ3 zero rooms'], 1)
        self.assertEqual(log['Rows failing any of DQ1/DQ2/DQ3'], 4)


class TestKeys(unittest.TestCase):
    def test_duplicate_booking_id_fails(self):
        with self.assertRaises(AssertionError):
            dq.check_keys(dq.add_flags(frame(row(1), row(1))))

    def test_id_with_two_attribute_sets_fails(self):
        d = frame(row(1), row(2, customer_home_city='Delhi'))
        with self.assertRaises(AssertionError):
            dq.check_keys(d.assign(customer_loyalty_tier=['None', 'Silver']).iloc[:2].assign(customer_loyalty_tier='None'))


class TestMainEndToEnd(unittest.TestCase):
    def test_main_writes_both_outputs_on_a_small_valid_extract(self):
        import contextlib, io, tempfile
        tiers = ['None', 'Silver', 'Gold', 'Platinum']
        rows = [row(i, customer_id=i, property_id=1 + i % 2, property_name=f'P{1 + i % 2}', customer_loyalty_tier=tiers[i % 4],
                    customer_segment=['Individual', 'Group', 'Corporate'][i % 3],
                    booking_status=['Completed', 'Cancelled', 'No-Show'][i % 3]) for i in range(1, 25)]
        rows.append(row(99, customer_id=99, checkout_date='2024-03-20', nights=0, total_amount=0.0, customer_loyalty_tier='Gold'))  # one DQ1 row
        d = pd.DataFrame(rows)[dq.COLUMNS]
        d.loc[d.booking_id == 99, 'property_id'] = 1; d.loc[d.booking_id == 99, 'property_name'] = 'P1'
        d['total_amount'] = d.adr * d.nights * d.num_rooms - d.discount_amount
        with tempfile.TemporaryDirectory() as t:
            src = os.path.join(t, 'in.csv'); d.to_csv(src, index=False)
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                dq.main(src, out=os.path.join(t, 'out'), expected_rows=len(d))
            clean = pd.read_csv(os.path.join(t, 'out', 'hotel_bookings_clean.csv'), keep_default_na=False, na_values=[''])
            log = pd.read_csv(os.path.join(t, 'out', 'data_quality_log.csv')).set_index('check').rows
        self.assertEqual(len(clean), len(d)); self.assertEqual(int(clean.valid_strict.sum()), len(d) - 1)
        self.assertEqual(log['DQ1 invalid stay (checkout <= checkin)'], 1)
        self.assertIn('DATA QUALITY LOG', buf.getvalue()); self.assertIn('A3 headline', buf.getvalue())

    def test_main_refuses_a_file_that_breaks_the_contract(self):
        import contextlib, io, tempfile
        d = frame(row(1, booking_status='Pending'))
        with tempfile.TemporaryDirectory() as t:
            src = os.path.join(t, 'in.csv'); d.to_csv(src, index=False)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(dq.SchemaError):
                dq.main(src, out=os.path.join(t, 'out'), expected_rows=1)
            self.assertFalse(os.path.exists(os.path.join(t, 'out', 'hotel_bookings_clean.csv')))


class TestRealDataContract(unittest.TestCase):
    def test_delivered_extract_satisfies_the_contract(self):
        path = os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')
        if not os.path.exists(path):
            self.skipTest('raw CSV not present (git-ignored)')
        d = dq.validate_schema(dq.load_raw(path)); dq.check_keys(d)
        self.assertEqual(len(d), 12000)


if __name__ == '__main__':
    unittest.main()
