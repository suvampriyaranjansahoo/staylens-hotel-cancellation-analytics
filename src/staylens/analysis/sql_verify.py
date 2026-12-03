"""
Step 3: build the normalised database from the CSV, run the two analytical SQL queries,
and prove the answers three ways (normalised SQL, flat-table SQL, pandas).
Also proves that every constraint in schema.sql actually rejects bad data.

Run:  python -m staylens.analysis.sql_verify [path/to/hotel_bookings.csv]
Needs only pandas + the standard library (sqlite3).
"""
import os, sys, sqlite3
import numpy as np
import pandas as pd

from staylens.paths import ROOT
SQL = os.path.join(ROOT, 'sql')
CSV = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')
DB = os.path.join(ROOT, 'results', 'data', 'hotel_bookings.sqlite')
EXPECTED_ROWS = 12000                      # contract for the delivered file
read = lambda name: open(os.path.join(SQL, name), encoding='utf-8').read()

# ------------------------------------------------------------------ load CSV (DQ7-safe) and stage it
df = pd.read_csv(CSV, keep_default_na=False, na_values=[''])
assert len(df) == EXPECTED_ROWS and set(df.customer_loyalty_tier) == {'None', 'Silver', 'Gold', 'Platinum'}
for c in ['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date']:
    df[c] = pd.to_datetime(df[c])

os.makedirs(os.path.dirname(DB), exist_ok=True)
if os.path.exists(DB): os.remove(DB)
con = sqlite3.connect(DB)
con.execute('PRAGMA foreign_keys = ON')
con.executescript(read('schema.sql'))
con.executescript(read('triggers_sqlite.sql'))
etl_head, etl_tail = read('etl_load.sql').split('-- (rows are loaded here)')
con.executescript(etl_head)
stg = df.copy()
for c in ['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date']:
    stg[c] = stg[c].dt.strftime('%Y-%m-%d')
stg = stg.astype(object).where(stg.notna(), None)
con.executemany('INSERT INTO stg_bookings_raw VALUES (' + ','.join('?' * 28) + ')', stg.values.tolist())
con.commit()
con.executescript(etl_tail)     # fires every CHECK / UNIQUE / FK / trigger on the real data: any violation would raise here
con.commit()
print('Schema, triggers and ETL ran with no constraint violations.\n')

# ------------------------------------------------------------------ idempotency: re-running the load must change nothing
TABLES = ['customers', 'properties', 'bookings', 'reviews', 'dq_issues']
count_all = lambda: {t: con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in TABLES}
before = count_all()
con.executescript(read('schema.sql'))         # IF NOT EXISTS: must be a no-op on a loaded database
con.executescript(read('triggers_sqlite.sql'))
con.executescript(etl_tail)                   # clears targets, reloads inside one transaction
con.commit()
after = count_all()
assert before == after, f'ETL is not idempotent: {before} -> {after}'
print('Idempotency: schema + triggers + ETL re-run on the loaded database; row counts unchanged', after, '\n')

q = lambda sql, *a: con.execute(sql, a).fetchall()
# ------------------------------------------------------------------ row counts vs pandas
a = df.copy()
a['f1'] = a.checkout_date <= a.checkin_date
a['f2'] = a.booking_date < a.customer_signup_date
a['f3'] = a.num_rooms == 0
a['f5'] = (a.booking_status == 'Cancelled') & a.review_rating.notna()
a['valid'] = ~(a.f1 | a.f2 | a.f3)
exp_reviews = int((a.valid & a.review_rating.notna() & (a.booking_status != 'Cancelled')).sum())
checks = {
    'customers': (q('SELECT COUNT(*) FROM customers')[0][0], df.customer_id.nunique()),
    'properties': (q('SELECT COUNT(*) FROM properties')[0][0], df.property_id.nunique()),
    'bookings (valid rows)': (q('SELECT COUNT(*) FROM bookings')[0][0], int(a.valid.sum())),
    'reviews': (q('SELECT COUNT(*) FROM reviews')[0][0], exp_reviews),
    'dq_issues DQ1': (q("SELECT COUNT(*) FROM dq_issues WHERE rule_id='DQ1'")[0][0], int(a.f1.sum())),
    'dq_issues DQ2': (q("SELECT COUNT(*) FROM dq_issues WHERE rule_id='DQ2'")[0][0], int(a.f2.sum())),
    'dq_issues DQ3': (q("SELECT COUNT(*) FROM dq_issues WHERE rule_id='DQ3'")[0][0], int(a.f3.sum())),
    'dq_issues DQ5': (q("SELECT COUNT(*) FROM dq_issues WHERE rule_id='DQ5'")[0][0], int(a.f5.sum())),
    "loyalty tier 'None' kept": (q("SELECT COUNT(*) FROM customers WHERE loyalty_tier='None'")[0][0], df.drop_duplicates('customer_id').customer_loyalty_tier.eq('None').sum()),
    'bookings with coupon': (q('SELECT COUNT(*) FROM bookings WHERE coupon_code IS NOT NULL')[0][0],
                             int((a.valid & a.coupon_code.notna() & (a.coupon_code != 'NONE')).sum())),
}
print('ROW COUNTS (database vs pandas)')
for k, (s, p) in checks.items():
    print(f'  {k:28s} db={s:6d}  pandas={int(p):6d}  {"OK" if s == int(p) else "MISMATCH"}')
    assert s == int(p), k

# ------------------------------------------------------------------ queries: one file per question in sql/queries/
QDIR = os.path.join(SQL, 'queries')
Q = {os.path.splitext(f)[0]: open(os.path.join(QDIR, f), encoding='utf-8').read() for f in sorted(os.listdir(QDIR)) if f.endswith('.sql')}
Q1_NAME = 'top_revenue_property_by_city'
Q2_NAME = 'repeat_customer_booking_gap'
Q2_RAW_NAME = 'repeat_customer_gap_unfiltered'
assert {Q1_NAME, Q2_NAME, Q2_RAW_NAME} <= set(Q), sorted(Q)
pg_expr = 'AVG(checkin_date - prev_checkin_date)'
assert pg_expr in Q[Q2_NAME], 'expected PostgreSQL date subtraction not found'
Q2_sqlite = Q[Q2_NAME].replace(pg_expr, 'AVG(julianday(checkin_date) - julianday(prev_checkin_date))')

# ------------------------------------------------------------------ A-Q1
print('\n' + '=' * 25 + ' Q1: top property per city by realized revenue ' + '=' * 25)
sql_q1 = pd.DataFrame(q(Q[Q1_NAME]), columns=['property_city', 'property_id', 'property_name', 'revenue'])
print(sql_q1.to_string(index=False, formatters={'revenue': '{:,.2f}'.format}))
v = a[a.valid & (a.booking_status == 'Completed')]
rev = v.groupby(['property_city', 'property_id', 'property_name'], as_index=False).total_amount.sum().rename(columns={'total_amount': 'revenue'})
rev['rnk'] = rev.groupby('property_city').revenue.rank(method='min', ascending=False)
pd_q1 = rev[rev.rnk == 1].sort_values('property_city').reset_index(drop=True)
flat_q1 = pd.DataFrame(q("""
  WITH r AS (SELECT property_city, property_id, property_name, SUM(total_amount) AS revenue
             FROM stg_bookings_raw
             WHERE booking_status = 'Completed' AND checkout_date > checkin_date AND num_rooms > 0
               AND booking_date >= customer_signup_date
             GROUP BY property_city, property_id, property_name),
       k AS (SELECT *, RANK() OVER (PARTITION BY property_city ORDER BY revenue DESC) AS rnk FROM r)
  SELECT property_city, property_id, property_name, revenue FROM k WHERE rnk = 1 ORDER BY property_city"""),
    columns=['property_city', 'property_id', 'property_name', 'revenue'])
def same(x, y):
    return (len(x) == len(y) and (x.property_id.values == y.property_id.values).all() and (x.property_city.values == y.property_city.values).all()
            and np.allclose(x.revenue.values.astype(float), y.revenue.values.astype(float), atol=0.01))
print(f'\n  normalised SQL == pandas : {same(sql_q1, pd_q1)}   | normalised SQL == flat-table SQL : {same(sql_q1, flat_q1)}   | rows: {len(sql_q1)} cities')
assert same(sql_q1, pd_q1) and same(sql_q1, flat_q1)
print('  ties at rank 1:', int(sql_q1.groupby('property_city').size().max() > 1))
# DQ4 demonstration: grouping by name would merge different hotels
names = a[a.valid & (a.booking_status == 'Completed')].groupby('property_name').property_id.nunique()
print('  DQ4 trap check - names that map to 2 property_ids:', list(names[names > 1].index))
wrong = pd.DataFrame(q("""SELECT p.property_name, SUM(b.total_amount) FROM bookings b JOIN properties p USING (property_id)
                          WHERE booking_status='Completed' AND p.property_name IN ('Hilltop Inn','Royal Orchid','Sea Breeze Resort','The Grand Plaza')
                          GROUP BY p.property_name"""), columns=['name', 'revenue_if_grouped_by_name_only'])
print('  (grouping those 4 names by name only would silently add two hotels together):'); print(wrong.to_string(index=False))

# ------------------------------------------------------------------ A-Q2
print('\n' + '=' * 25 + ' Q2: customers with average gap < 30 days ' + '=' * 25)
sql_q2 = q(Q2_sqlite)[0][0]
c = v.sort_values(['customer_id', 'checkin_date']).copy()
c['gap'] = c.groupby('customer_id').checkin_date.diff().dt.days
g = c.dropna(subset=['gap']).groupby('customer_id').gap.mean()
pd_q2 = int((g < 30).sum())
flat_q2 = q("""
  WITH o AS (SELECT customer_id, checkin_date,
                    LAG(checkin_date) OVER (PARTITION BY customer_id ORDER BY checkin_date) AS prev
             FROM stg_bookings_raw
             WHERE booking_status = 'Completed' AND checkout_date > checkin_date AND num_rooms > 0
               AND booking_date >= customer_signup_date),
       gp AS (SELECT customer_id, AVG(julianday(checkin_date) - julianday(prev)) AS g FROM o WHERE prev IS NOT NULL GROUP BY customer_id)
  SELECT COUNT(*) FROM gp WHERE g < 30""")[0][0]
print(f'  A-Q2 answer: normalised SQL = {sql_q2} | flat-table SQL = {flat_q2} | pandas = {pd_q2}   -> {"ALL THREE AGREE" if sql_q2 == flat_q2 == pd_q2 else "MISMATCH"}')
assert sql_q2 == flat_q2 == pd_q2
n_c = v.customer_id.nunique(); n_multi = int((v.groupby('customer_id').size() >= 2).sum())
print(f'  Completed-booking customers: {n_c} | with 2+ Completed bookings (have a gap): {n_multi} | with exactly 1 (excluded): {n_c - n_multi}')
print('  avg-gap distribution over customers with a gap (days):', g.describe().round(1).to_dict())
c['gap_out'] = (c.checkin_date - c.groupby('customer_id').checkout_date.shift()).dt.days
g2 = c.dropna(subset=['gap_out']).groupby('customer_id').gap_out.mean()
print(f'  Sensitivity: if gap = next check-in minus previous CHECK-OUT instead: {int((g2 < 30).sum())} customers (the metric is defined on check-in order, so the check-in to check-in definition is the answer)')
print(f'  Same-day or overlapping check-ins (gap <= 0): {int((c.gap <= 0).sum())} rows')
# all-Completed (no cleaning rules) version of A-Q2, run on the flat staging table, checked against pandas on the raw rows
raw_c = df[df.booking_status == 'Completed'].sort_values(['customer_id', 'checkin_date']).copy()
raw_c['gap'] = raw_c.groupby('customer_id').checkin_date.diff().dt.days
pd_raw = int((raw_c.dropna(subset=['gap']).groupby('customer_id').gap.mean() < 30).sum())
sql_raw = q(Q[Q2_RAW_NAME].replace('hotel_bookings_flat', 'stg_bookings_raw').replace(pg_expr, 'AVG(julianday(checkin_date) - julianday(prev_checkin_date))'))[0][0]
print(f'  A-Q2 on ALL Completed rows (no cleaning): flat-table SQL = {sql_raw} | pandas = {pd_raw}   -> {"AGREE" if sql_raw == pd_raw else "MISMATCH"}')
assert sql_raw == pd_raw == 445      # regression pin for the delivered file (flat table, no exclusions)
raw_rev = df[df.booking_status == 'Completed'].groupby(['property_city', 'property_id']).total_amount.sum().reset_index()
raw_rev['rnk'] = raw_rev.groupby('property_city').total_amount.rank(method='min', ascending=False)
assert (raw_rev[raw_rev.rnk == 1].sort_values('property_city').property_id.values == sql_q1.property_id.values).all()
print('  A-Q1 top property per city is IDENTICAL with or without the rule_id 1/2/3 exclusions')

# ------------------------------------------------------------------ negative tests: do the constraints really bite?
print('\n' + '=' * 25 + ' CONSTRAINT TESTS (each bad row must be rejected) ' + '=' * 25)
base = dict(zip([d[0] for d in con.execute('SELECT * FROM bookings LIMIT 1').description], con.execute('SELECT * FROM bookings WHERE booking_status = "Completed" LIMIT 1').fetchone()))
cust_signup = q('SELECT signup_date FROM customers WHERE customer_id = ?', base['customer_id'])[0][0]
def try_insert(label, table, row):
    cols = ','.join(row); ph = ','.join('?' * len(row))
    try:
        con.execute('SAVEPOINT t'); con.execute(f'INSERT INTO {table} ({cols}) VALUES ({ph})', list(row.values()))
        con.execute('ROLLBACK TO t'); con.execute('RELEASE t'); print(f'  FAIL (row was accepted): {label}'); return False
    except sqlite3.Error as e:
        con.execute('ROLLBACK TO t'); con.execute('RELEASE t'); print(f'  PASS  {label:58s} -> {str(e)[:70]}'); return True
def mod(**kw):
    r = dict(base); r['booking_id'] = 9999999; r.update(kw); return r
ok = [
    try_insert('DQ1  checkout = checkin', 'bookings', mod(checkout_date=base['checkin_date'])),
    try_insert('DQ1  checkout before checkin', 'bookings', mod(checkout_date='2000-01-01')),
    try_insert('DQ3  num_rooms = 0', 'bookings', mod(num_rooms=0, total_amount=0, discount_amount=0, coupon_code=None)),
    try_insert('total_amount breaks the pricing identity', 'bookings', mod(total_amount=base['total_amount'] + 500)),
    try_insert('coupon present but discount = 0', 'bookings', mod(coupon_code='SAVE10', discount_amount=0, total_amount=base['adr'] * base['nights'] * base['num_rooms'])),
    try_insert('orphan customer_id (foreign key)', 'bookings', mod(customer_id=99999)),
    try_insert("booking_status = 'Pending'", 'bookings', mod(booking_status='Pending')),
    try_insert('DQ2  booking before signup (trigger)', 'bookings', mod(booking_date='1999-01-01')),
    try_insert('DQ4  duplicate (property_name, property_city)', 'properties',
               dict(zip(['property_id', 'property_name', 'property_city', 'star_rating', 'property_type', 'total_rooms'],
                        [(9001,) + tuple(q('SELECT property_name, property_city, star_rating, property_type, total_rooms FROM properties WHERE property_id=1')[0])][0]))),
    try_insert("loyalty tier 'Bronze'", 'customers', dict(customer_id=9001, customer_name='X', customer_segment='Group', signup_date='2022-01-01', home_city='Goa', loyalty_tier='Bronze')),
    try_insert('DQ6  Individual rating 8 on a 5-point scale', 'reviews', dict(booking_id=base['booking_id'] + 0, review_rating=8, rating_scale=5, review_date='2024-12-31')),
]
# DQ5 trigger: review on a Cancelled booking
canc = q("SELECT booking_id FROM bookings WHERE booking_status='Cancelled' LIMIT 1")[0][0]
ok.append(try_insert('DQ5  review on a Cancelled booking (trigger)', 'reviews', dict(booking_id=canc, review_rating=3, rating_scale=5, review_date='2024-12-31')))
# the SAME property name in a DIFFERENT city must be accepted (this is what DQ4 requires)
row = dict(zip(['property_id', 'property_name', 'property_city', 'star_rating', 'property_type', 'total_rooms'],
               [9002] + list(q("SELECT property_name FROM properties WHERE property_id=1")[0]) + ['Pune', 3, 'Budget', 50]))
try:
    con.execute('SAVEPOINT t'); con.execute('INSERT INTO properties VALUES (?,?,?,?,?,?)', list(row.values())); con.execute('ROLLBACK TO t'); con.execute('RELEASE t')
    print('  PASS  same property_name in a different city IS allowed (DQ4)'); ok.append(True)
except sqlite3.Error as e:
    con.execute('ROLLBACK TO t'); con.execute('RELEASE t'); print('  FAIL', e); ok.append(False)
print(f'\n  {sum(ok)}/{len(ok)} constraint tests passed')
assert all(ok)

# ------------------------------------------------------------------ do the indexes get used?
print('\n' + '=' * 25 + ' EXPLAIN QUERY PLAN (index evidence) ' + '=' * 25)
con.execute('ANALYZE')
def plan(label, sql):
    print(f'  {label}')
    for r in con.execute('EXPLAIN QUERY PLAN ' + sql).fetchall(): print('     ', r[3])
plan('A-Q1 (aggregation step):', "SELECT property_id, SUM(total_amount) FROM bookings WHERE booking_status='Completed' GROUP BY property_id")
plan('A-Q2 (window step):', "SELECT customer_id, checkin_date, LAG(checkin_date) OVER (PARTITION BY customer_id ORDER BY checkin_date) FROM bookings WHERE booking_status='Completed'")
con.close()
print('\nDatabase saved to', os.path.abspath(DB))
