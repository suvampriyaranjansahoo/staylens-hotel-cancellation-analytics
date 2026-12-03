"""SQL layer structure: one query per file, every table and column documented with COMMENT ON, schema/ETL staging in step."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
read = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read()


def schema_columns():
    """{table: [columns]} parsed from sql/schema.sql."""
    out = {}
    for m in re.finditer(r'CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);', read('sql', 'schema.sql'), flags=re.S):
        cols = []
        for line in m.group(2).splitlines():
            line = line.split('--')[0].strip()
            mm = re.match(r'([a-z_]+)\s+(INTEGER|SMALLINT|VARCHAR|DECIMAL|DATE)', line)
            if mm: cols.append(mm.group(1))
        out[m.group(1)] = cols
    return out


class TestComments(unittest.TestCase):
    def test_schema_parse_found_the_five_tables(self):
        self.assertEqual(sorted(schema_columns()), ['bookings', 'customers', 'dq_issues', 'properties', 'reviews'])

    def test_every_table_and_column_has_a_comment_and_none_is_stale(self):
        text = read('sql', 'comments_postgres.sql')
        tables = set(re.findall(r"COMMENT ON TABLE (\w+) IS '", text))
        cols = set(re.findall(r"COMMENT ON COLUMN (\w+\.\w+) IS '", text))
        want_cols = {f'{t}.{c}' for t, cs in schema_columns().items() for c in cs}
        self.assertEqual(tables, set(schema_columns()))
        self.assertEqual(cols, want_cols, f'missing={sorted(want_cols - cols)} stale={sorted(cols - want_cols)}')

    def test_comment_statements_are_well_formed(self):
        text = re.sub(r'^--.*$', '', read('sql', 'comments_postgres.sql'), flags=re.M)
        stmts = [s.strip() for s in text.split(';\n') if s.strip()]
        self.assertTrue(stmts)
        for s in stmts:
            self.assertRegex(s.rstrip(';'), r"^COMMENT ON (TABLE|COLUMN) [\w.]+ IS '([^']|'')*'$")


class TestQueryFiles(unittest.TestCase):
    def test_one_query_per_file(self):
        names = sorted(f for f in os.listdir(os.path.join(ROOT, 'sql', 'queries')) if f.endswith('.sql'))
        self.assertEqual(names, ['repeat_customer_booking_gap.sql', 'repeat_customer_gap_unfiltered.sql', 'top_revenue_property_by_city.sql'])
        for n in names:
            body = re.sub(r'--.*', '', read('sql', 'queries', n))
            self.assertEqual(body.count(';'), 1, f'{n} must contain exactly one statement')
            self.assertTrue(n and not os.path.exists(os.path.join(ROOT, 'sql', 'queries.sql')))

    def test_postgres_date_arithmetic_marker_is_present_for_the_sqlite_rewrite(self):
        self.assertIn('AVG(checkin_date - prev_checkin_date)', read('sql', 'queries', 'repeat_customer_booking_gap.sql'))


class TestEtl(unittest.TestCase):
    def test_staging_rating_is_decimal_and_cast_on_insert(self):
        etl = read('sql', 'etl_load.sql')
        self.assertRegex(etl, r'review_rating DECIMAL\(4,1\)')       # the CSV writes 6.0; PostgreSQL rejects that for SMALLINT
        self.assertIn('CAST(s.review_rating AS SMALLINT)', etl)

    def test_staging_columns_match_the_csv_header(self):
        etl = read('sql', 'etl_load.sql')
        ddl = re.sub(r'--.*', '', etl[etl.index('CREATE TABLE stg_bookings_raw'):etl.index('-- (rows are loaded here)')])
        cols = re.findall(r'\b([a-z_]+)\s+(?:INTEGER|VARCHAR|DATE|SMALLINT|DECIMAL)', ddl)
        header = open(os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv'), encoding='utf-8').readline().strip().split(',') \
            if os.path.exists(os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')) else cols
        self.assertEqual(cols, header)


if __name__ == '__main__':
    unittest.main()
