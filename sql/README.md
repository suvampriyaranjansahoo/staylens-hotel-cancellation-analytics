# SQL layer

| File | Purpose |
|---|---|
| `schema.sql` | Five normalised tables, CHECKs, keys, indexes. `IF NOT EXISTS` everywhere: running it again changes nothing and deletes nothing |
| `triggers_sqlite.sql` / `triggers_postgres.sql` | Cross-table rules a CHECK cannot express (DQ2, DQ5), enforced from both parent and child side. Each trigger is dropped before it is created, so both files are re-runnable |
| `comments_postgres.sql` | `COMMENT ON` for every table and column (the in-database data dictionary). Idempotent. `tests/test_sql_files.py` fails if a column in `schema.sql` has no comment |
| `etl_load.sql` | Staging table -> normalised tables. Staging is dropped and recreated; the load runs as **one transaction that first empties the targets**, so a re-run gives the same result and a failure leaves the previous data untouched |
| `teardown.sql` | Full reset (drops every project table). Destroys all data |
| `queries/` | One file per question: `top_revenue_property_by_city.sql` (top property per city), `repeat_customer_booking_gap.sql` (customers with average gap under 30 days), `repeat_customer_gap_unfiltered.sql` (same on the flat table, no cleaning). PostgreSQL syntax; each is checked against pandas |
| `sql/tests/test_postgres.sql` | 14 PostgreSQL checks run by CI |

## SQLite (offline harness)

`make sql` (or `python -m staylens.analysis.sql_verify`) rebuilds `results/data/hotel_bookings.sqlite`, loads the CSV into staging, runs the ETL, compares every count with pandas, re-runs schema + triggers + ETL and asserts the counts are unchanged, then proves each constraint rejects bad data. For SQLite only, the one PostgreSQL date subtraction in `repeat_customer_booking_gap.sql` is rewritten to `julianday()`.

## PostgreSQL (canonical target)

One command loads the real extract and checks it against pandas (needs a server and the `psql` client, and destroys the project tables in that database):

```bash
export PGHOST=localhost PGUSER=postgres PGPASSWORD=... PGDATABASE=stay_test
make pg-verify          # = python tools/verify_postgres.py data/raw/hotel_bookings.csv
```

It runs teardown, schema, triggers and comments, `\copy`s the CSV into staging, runs the ETL twice, compares the five row counts, runs `queries/top_revenue_property_by_city.sql` and `repeat_customer_booking_gap.sql` exactly as written, and writes `results/data/postgres_verification.json`. By hand, the same sequence is:

```bash
psql -v ON_ERROR_STOP=1 -f sql/schema.sql -f sql/triggers_postgres.sql -f sql/comments_postgres.sql
# staging: the CREATE TABLE part of etl_load.sql, then
#   \copy stg_bookings_raw FROM 'data/raw/hotel_bookings.csv' CSV HEADER
# then the transactional load (everything after the "-- (rows are loaded here)" marker)
```

`\copy` keeps the text `None` in `loyalty_tier` (only an empty cell becomes NULL), so DQ7 does not bite. The CSV writes ratings as `6.0`, so staging holds `review_rating` as `DECIMAL(4,1)` and the load casts to `SMALLINT`; an earlier version typed it `SMALLINT`, which SQLite accepted and PostgreSQL rejected.

**Status.** Executed on PostgreSQL 16.15 on 2026-12-03: 14/14 checks in `sql/tests/test_postgres.sql`, schema and triggers applied twice, teardown then rebuild, 40 comments present, and the full real-data run (12/12 checks; counts 800 / 60 / 11,661 / 4,949 / 393, identical to SQLite). The GitHub Actions `postgres` job runs the same commands but **has not been observed running on GitHub**.

Triggers make schema migrations non-trivial: change both trigger files and both test scripts together.
