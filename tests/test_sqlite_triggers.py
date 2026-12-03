"""Constraint and trigger tests for sql/schema.sql + sql/triggers_sqlite.sql. Self-contained: needs no raw data.
Mirrors sql/tests/test_postgres.sql (same rules, same cases) so the two dialects cannot drift apart.
Run:  python -m unittest tests.test_sqlite_triggers
"""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, sqlite3, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()

BOOKING = ("INSERT INTO bookings (booking_id, customer_id, property_id, booking_date, checkin_date, checkout_date, room_type, num_rooms, "
           "nights, booking_channel, adr, discount_amount, coupon_code, total_amount, payment_method, booking_status) "
           "VALUES (?, 1, 1, ?, ?, ?, 'Standard', ?, 2, 'OTA', 1000, 0, NULL, ?, 'UPI', ?)")


class TestSchemaAndTriggers(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')
        self.con.execute('PRAGMA foreign_keys = ON')
        self.con.executescript(read('sql', 'schema.sql'))
        self.con.executescript(read('sql', 'triggers_sqlite.sql'))
        self.con.execute("INSERT INTO customers VALUES (1, 'Test Guest', 'Corporate', '2024-03-01', 'Delhi', 'None')")   # DQ7: tier 'None' accepted
        self.con.execute("INSERT INTO properties VALUES (1, 'Test Inn', 'Goa', 4, 'Luxury', 50)")
        self.booking(1, '2024-03-10', '2024-04-01', '2024-04-03', 1, 2000, 'Completed')
        self.booking(2, '2024-03-10', '2024-05-01', '2024-05-03', 1, 2000, 'Cancelled')
        self.con.execute("INSERT INTO reviews VALUES (1, 8, 10, '2024-04-10')")                                          # DQ6: 8 on a 10-point scale

    def tearDown(self): self.con.close()

    def booking(self, bid, booked, cin, cout, rooms, total, status):
        self.con.execute(BOOKING, (bid, booked, cin, cout, rooms, total, status))

    def rejected(self, sql, params=()):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute(sql, params)

    # ---------------------------------------------------------------- insert paths (rules DQ1 to DQ6)
    def test_dq1_invalid_stay_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError): self.booking(3, '2024-03-10', '2024-04-01', '2024-04-01', 1, 1000, 'Completed')

    def test_dq2_booking_before_signup_rejected_on_insert(self):
        with self.assertRaises(sqlite3.IntegrityError): self.booking(4, '2024-02-01', '2024-04-01', '2024-04-03', 1, 2000, 'Completed')

    def test_dq3_zero_rooms_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError): self.booking(5, '2024-03-10', '2024-04-01', '2024-04-03', 0, 0, 'Completed')

    def test_dq4_duplicate_name_and_city_rejected_but_other_city_allowed(self):
        self.rejected("INSERT INTO properties VALUES (2, 'Test Inn', 'Goa', 3, 'Budget', 20)")
        self.con.execute("INSERT INTO properties VALUES (3, 'Test Inn', 'Pune', 3, 'Budget', 20)")

    def test_dq5_review_on_cancelled_rejected_on_insert(self):
        self.rejected("INSERT INTO reviews VALUES (2, 8, 10, '2024-05-10')")

    def test_dq6_rating_above_its_scale_rejected(self):
        self.booking(6, '2024-03-11', '2024-06-01', '2024-06-03', 1, 2000, 'Completed')
        self.rejected("INSERT INTO reviews VALUES (6, 8, 5, '2024-06-10')")

    # ---------------------------------------------------------------- update paths and parent-side triggers (the gaps this file closes)
    def test_dq2_update_booking_date_to_before_signup_rejected(self):
        self.rejected("UPDATE bookings SET booking_date = '2024-02-01' WHERE booking_id = 1")

    def test_dq2_move_signup_after_existing_booking_rejected(self):
        self.rejected("UPDATE customers SET signup_date = '2024-04-01' WHERE customer_id = 1")

    def test_dq5_cancel_booking_that_has_a_review_rejected(self):
        self.rejected("UPDATE bookings SET booking_status = 'Cancelled' WHERE booking_id = 1")

    def test_dq5_move_review_onto_cancelled_booking_rejected(self):
        self.rejected("UPDATE reviews SET booking_id = 2 WHERE booking_id = 1")

    # ---------------------------------------------------------------- controls: legitimate changes still work
    def test_control_legitimate_updates_accepted(self):
        self.con.execute("UPDATE bookings SET booking_status = 'No-Show' WHERE booking_id = 2")          # no review on it
        self.con.execute("UPDATE customers SET signup_date = '2024-03-05' WHERE customer_id = 1")        # still before the bookings
        self.con.execute("UPDATE bookings SET booking_date = '2024-03-12' WHERE booking_id = 1")         # still after signup
        self.assertEqual(self.con.execute("SELECT booking_status FROM bookings WHERE booking_id = 2").fetchone()[0], 'No-Show')

    def test_every_rule_has_an_insert_and_an_update_trigger(self):
        names = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        self.assertEqual(names, {'trg_dq2_booking_before_signup', 'trg_dq2_booking_before_signup_upd', 'trg_dq2_signup_after_booking',
                                 'trg_dq5_review_on_cancelled', 'trg_dq5_review_on_cancelled_upd', 'trg_dq5_cancel_with_review'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
