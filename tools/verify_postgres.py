"""Load the real booking extract into PostgreSQL and prove the result matches pandas.

What it does (all through the `psql` client, so no extra Python package is needed):
  1. teardown -> schema -> triggers -> comments            (also proves the files apply to an empty database)
  2. staging table + \\copy of data/raw/hotel_bookings.csv   (COPY keeps the text 'None' in loyalty tier: DQ7)
  3. transactional ETL, then the ETL again                  (row counts must not change: re-run safety)
  4. row counts of the five tables vs an independent pandas computation
  5. sql/queries/top_revenue_property_by_city.sql and repeat_customer_booking_gap.sql as written (PostgreSQL syntax, no rewriting) vs pandas
  6. writes results/data/postgres_verification.json         (server version, counts, every check)

Run:   PGHOST=... PGUSER=... PGPASSWORD=... PGDATABASE=... python tools/verify_postgres.py [path/to/hotel_bookings.csv]
Needs: a reachable PostgreSQL server and the psql client. Destroys the project tables in that database (teardown.sql).
Exit code 0 only if every check passes.
"""
import datetime as dt
import json
import os
import subprocess
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL = os.path.join(ROOT, 'sql')
CSV = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')
OUT = os.path.join(ROOT, 'results', 'data', 'postgres_verification.json')
TABLES = ['customers', 'properties', 'bookings', 'reviews', 'dq_issues']
MARK = '-- (rows are loaded here)'


def psql(*args, capture=False):
    cmd = ['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f'psql failed: {" ".join(args)[:200]}\n{r.stderr.strip()}')
    return r.stdout if capture else None


def scalar(sql):
    return psql('-At', '-c', sql, capture=True).strip()


def rows(sql_text):
    out = psql('-At', '-F', '|', '-c', sql_text, capture=True)
    return [l.split('|') for l in out.splitlines() if l.strip()]


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


def expected_from_pandas():
    """Independent of every SQL file: applies DQ1-DQ3 and DQ5 to the raw CSV in pandas."""
    d = pd.read_csv(CSV, keep_default_na=False, na_values=[''])
    for c in ['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date']:
        d[c] = pd.to_datetime(d[c])
    f1, f2, f3 = d.checkout_date <= d.checkin_date, d.booking_date < d.customer_signup_date, d.num_rooms == 0
    f5 = (d.booking_status == 'Cancelled') & d.review_rating.notna()
    ok = ~(f1 | f2 | f3)
    exp = {'customers': d.customer_id.nunique(), 'properties': d.property_id.nunique(), 'bookings': int(ok.sum()),
           'reviews': int((ok & d.review_rating.notna() & (d.booking_status != 'Cancelled')).sum()),
           'dq_issues': int(f1.sum() + f2.sum() + f3.sum() + f5.sum())}
    v = d[ok & (d.booking_status == 'Completed')]
    rev = v.groupby(['property_city', 'property_id'], as_index=False).total_amount.sum()
    rev['rnk'] = rev.groupby('property_city').total_amount.rank(method='min', ascending=False)
    top = rev[rev.rnk == 1].sort_values('property_city')
    c = v.sort_values(['customer_id', 'checkin_date']).copy()
    c['gap'] = c.groupby('customer_id').checkin_date.diff().dt.days
    q2 = int((c.dropna(subset=['gap']).groupby('customer_id').gap.mean() < 30).sum())
    return exp, top, q2


def main():
    if not os.path.exists(CSV):
        sys.exit(f'{CSV} not found. Place the supplied extract there (see data/README.md).')
    checks = []

    def check(name, got, want):
        ok = bool(got == want)
        checks.append({'check': name, 'postgres': got, 'expected': want, 'ok': ok})
        print(f'  {"PASS" if ok else "FAIL"}  {name}: postgres={got} expected={want}')

    version = scalar('SHOW server_version')
    print(f'PostgreSQL {version}')
    print('1. teardown, schema, triggers, comments')
    psql('-f', os.path.join(SQL, 'teardown.sql'))
    psql('-f', os.path.join(SQL, 'schema.sql'), '-f', os.path.join(SQL, 'triggers_postgres.sql'), '-f', os.path.join(SQL, 'comments_postgres.sql'))
    print('2. stage the CSV with \\copy')
    head, tail = read('sql', 'etl_load.sql').split(MARK)
    psql('-c', head)
    psql('-c', f"\\copy stg_bookings_raw FROM '{CSV}' CSV HEADER")
    check('staging rows', int(scalar('SELECT count(*) FROM stg_bookings_raw')), 12000)
    check("loyalty tier 'None' kept as text (DQ7)", int(scalar("SELECT count(*) FROM stg_bookings_raw WHERE customer_loyalty_tier = 'None'")),
          int((pd.read_csv(CSV, keep_default_na=False, na_values=['']).customer_loyalty_tier == 'None').sum()))
    print('3. transactional ETL, then again')
    psql('-c', tail)
    counts1 = {t: int(scalar(f'SELECT count(*) FROM {t}')) for t in TABLES}
    psql('-c', tail)
    counts2 = {t: int(scalar(f'SELECT count(*) FROM {t}')) for t in TABLES}
    check('ETL re-run leaves counts unchanged', counts2, counts1)
    print('4. row counts vs pandas')
    exp, top, q2 = expected_from_pandas()
    for t in TABLES:
        check(f'rows in {t}', counts1[t], int(exp[t]))
    print('5. analytical queries as written in sql/queries/')
    pg_q1 = pd.DataFrame(rows(read('sql', 'queries', 'top_revenue_property_by_city.sql')), columns=['property_city', 'property_id', 'property_name', 'revenue'])
    check('A_Q1 cities returned', len(pg_q1), len(top))
    check('A_Q1 top property per city', list(zip(pg_q1.property_city, pg_q1.property_id.astype(int))),
          list(zip(top.property_city, top.property_id.astype(int))))
    check('A_Q1 revenue within 0.01', bool((pg_q1.revenue.astype(float).values - top.total_amount.values).__abs__().max() <= 0.01), True)
    check('A_Q2 customers with average gap < 30 days', int(rows(read('sql', 'queries', 'repeat_customer_booking_gap.sql'))[0][0]), q2)
    ok = all(c['ok'] for c in checks)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump({'server_version': version, 'verified_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d'), 'csv_rows': 12000,
                   'table_counts': counts1, 'all_passed': ok, 'checks': checks}, f, indent=2, default=str)
        f.write('\n')
    print(f'\n{sum(c["ok"] for c in checks)}/{len(checks)} checks passed -> {os.path.relpath(OUT, ROOT)}')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
