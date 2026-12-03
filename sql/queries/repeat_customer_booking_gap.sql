-- sql/queries/repeat_customer_booking_gap.sql  (PostgreSQL syntax; src/staylens/analysis/sql_verify.py rewrites the date arithmetic for SQLite)
-- Source: normalised schema (schema.sql + etl_load.sql) unless the header below says otherwise.
-- Customers whose AVERAGE gap between consecutive Completed bookings (ordered by check-in date) is under 30 days.
-- Gap = checkin_date minus the previous Completed booking's checkin_date. A customer with one Completed booking
-- has no gap (LAG is NULL) and is excluded.
WITH ordered AS (
  SELECT customer_id,
         checkin_date,
         LAG(checkin_date) OVER (PARTITION BY customer_id ORDER BY checkin_date) AS prev_checkin_date
  FROM bookings
  WHERE booking_status = 'Completed'
),
gaps AS (
  SELECT customer_id,
         AVG(checkin_date - prev_checkin_date) AS avg_gap_days      -- PostgreSQL: date - date = whole days
  FROM ordered
  WHERE prev_checkin_date IS NOT NULL
  GROUP BY customer_id
)
SELECT COUNT(*) AS customers_with_avg_gap_under_30d
FROM gaps
WHERE avg_gap_days < 30;

-- Dialect notes for repeat_customer_booking_gap (only the AVG(...) line changes):
--   SQLite : AVG(julianday(checkin_date) - julianday(prev_checkin_date))
--   MySQL  : AVG(DATEDIFF(checkin_date, prev_checkin_date))
--   SQL Server: AVG(DATEDIFF(day, prev_checkin_date, checkin_date) * 1.0)
