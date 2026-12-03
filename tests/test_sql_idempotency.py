"""Re-run safety of the SQL layer (SQLite). Self-contained: builds a tiny staging set, needs no raw data.
Run:  python -m unittest tests.test_sql_idempotency
"""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, sqlite3, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()
TABLES = ['customers', 'properties', 'bookings', 'reviews', 'dq_issues']


def stg_row(bid, cust, signup, booked, cin, cout, review=None, status='Completed', segment='Corporate'):
    # 28 staging columns, in the order of stg_bookings_raw
    return (bid, cust, f'Customer_{cust}', segment, signup, 'Delhi', 'None', 1, 'Test Inn', 'Goa', 4, 'Luxury', 50,
            booked, cin, cout, 'Standard', 1, 2, 'OTA', 1000.0, 0.0, 'NONE', 2000.0, 'UPI', status, review,
            '2024-04-10' if review else None)


ROWS = [stg_row(1, 1, '2024-03-01', '2024-03-10', '2024-04-01', '2024-04-03', review=8),   # clean, reviewed (10-point scale)
        stg_row(2, 2, '2024-03-01', '2024-03-10', '2024-05-01', '2024-05-01'),             # DQ1: checkout == checkin
        stg_row(3, 3, '2024-06-01', '2024-05-01', '2024-07-01', '2024-07-03')]             # DQ2: booked before signup


class TestIdempotency(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')
        self.con.execute('PRAGMA foreign_keys = ON')
        self.head, self.tail = read('sql', 'etl_load.sql').split('-- (rows are loaded here)')

    def tearDown(self): self.con.close()

    def counts(self): return {t: self.con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in TABLES}

    def build(self):
        self.con.executescript(read('sql', 'schema.sql'))
        self.con.executescript(read('sql', 'triggers_sqlite.sql'))
        self.con.executescript(self.head)
        self.con.executemany('INSERT INTO stg_bookings_raw VALUES (' + ','.join('?' * 28) + ')', ROWS)
        self.con.commit()

    def test_schema_and_triggers_rerun_without_error_or_data_loss(self):
        self.build(); self.con.executescript(self.tail)
        before = self.counts()
        self.con.executescript(read('sql', 'schema.sql'))
        self.con.executescript(read('sql', 'triggers_sqlite.sql'))
        self.assertEqual(before, self.counts())

    def test_etl_twice_gives_identical_counts(self):
        self.build()
        self.con.executescript(self.tail); first = self.counts()
        self.con.executescript(self.tail); second = self.counts()
        self.assertEqual(first, second)
        self.assertEqual(first, dict(customers=3, properties=1, bookings=1, reviews=1, dq_issues=2))

    def test_failed_load_rolls_back_and_keeps_previous_data(self):
        self.build(); self.con.executescript(self.tail); good = self.counts()
        self.con.execute("UPDATE stg_bookings_raw SET adr = 0 WHERE booking_id = 1")    # violates CHECK (adr > 0) mid-load
        self.con.commit()
        with self.assertRaises(sqlite3.Error):
            self.con.executescript(self.tail)
        self.con.execute('ROLLBACK') if self.con.in_transaction else None
        self.assertEqual(good, self.counts(), 'a failed reload must not leave a half-empty database')

    def test_triggers_still_fire_after_rerun(self):
        self.build(); self.con.executescript(self.tail)
        self.con.executescript(read('sql', 'triggers_sqlite.sql'))
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO bookings (booking_id, customer_id, property_id, booking_date, checkin_date, checkout_date, "
                             "room_type, num_rooms, nights, booking_channel, adr, discount_amount, coupon_code, total_amount, "
                             "payment_method, booking_status) VALUES (99, 3, 1, '2024-05-01', '2024-07-01', '2024-07-03', "
                             "'Standard', 1, 2, 'OTA', 1000, 0, NULL, 2000, 'UPI', 'Completed')")   # customer 3 signs up 2024-06-01

    def test_teardown_removes_everything(self):
        self.build(); self.con.executescript(self.tail)
        self.con.executescript(read('sql', 'teardown.sql'))
        left = self.con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','trigger','index') AND name NOT LIKE 'sqlite_%'").fetchall()
        self.assertEqual(left, [])
        self.con.executescript(read('sql', 'schema.sql'))      # and it can be rebuilt


if __name__ == '__main__':
    unittest.main()
