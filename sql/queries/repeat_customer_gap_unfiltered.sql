-- sql/queries/repeat_customer_gap_unfiltered.sql  (PostgreSQL syntax; src/staylens/analysis/sql_verify.py rewrites the date arithmetic for SQLite)
-- Source: normalised schema (schema.sql + etl_load.sql) unless the header below says otherwise.
-- Literal reading (no extra cleaning): every Completed booking, with NO extra cleaning rules, on the flat (denormalised) table
-- hotel_bookings_flat = the CSV loaded as one table. Same logic as repeat_customer_booking_gap; only the source table and the absence of the
-- DQ1/2/3 filters differ. Answer: 445 customers (the cleaned version above gives 419).
WITH ordered AS (
  SELECT customer_id,
         checkin_date,
         LAG(checkin_date) OVER (PARTITION BY customer_id ORDER BY checkin_date) AS prev_checkin_date
  FROM hotel_bookings_flat
  WHERE booking_status = 'Completed'
),
gaps AS (
  SELECT customer_id,
         AVG(checkin_date - prev_checkin_date) AS avg_gap_days
  FROM ordered
  WHERE prev_checkin_date IS NOT NULL
  GROUP BY customer_id
)
SELECT COUNT(*) AS customers_with_avg_gap_under_30d
FROM gaps
WHERE avg_gap_days < 30;
