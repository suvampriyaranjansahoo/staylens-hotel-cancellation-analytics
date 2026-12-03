"""The committed PostgreSQL verification record (made by `make pg-verify`) must agree with what the pipeline produced."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import json, os, unittest
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REC = os.path.join(ROOT, 'results', 'data', 'postgres_verification.json')


class TestPostgresEvidence(unittest.TestCase):
    def setUp(self):
        if not os.path.exists(REC): self.skipTest('no PostgreSQL verification record (run `make pg-verify` against a server)')
        with open(REC, encoding='utf-8') as f:
            self.rec = json.load(f)

    def test_every_check_passed(self):
        self.assertTrue(self.rec['all_passed']); self.assertTrue(all(c['ok'] for c in self.rec['checks']))
        self.assertGreaterEqual(len(self.rec['checks']), 10)

    def test_counts_match_the_data_quality_log(self):
        log = os.path.join(ROOT, 'results', 'data', 'data_quality_log.csv')
        if not os.path.exists(log): self.skipTest('no DQ log')
        l = pd.read_csv(log).set_index('check').rows
        t = self.rec['table_counts']
        self.assertEqual(t['bookings'], 12000 - int(l['Rows failing any of DQ1/DQ2/DQ3']))

    def test_counts_match_the_sqlite_build_when_present(self):
        import sqlite3
        db = os.path.join(ROOT, 'results', 'data', 'hotel_bookings.sqlite')
        if not os.path.exists(db): self.skipTest('no SQLite build')
        con = sqlite3.connect(db)
        lite = {t: con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in self.rec['table_counts']}
        con.close()
        self.assertEqual(lite, self.rec['table_counts'], 'PostgreSQL and SQLite loaded different row counts')


if __name__ == '__main__':
    unittest.main()
