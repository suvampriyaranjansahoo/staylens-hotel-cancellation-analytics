-- =====================================================================================
-- Load: flat CSV -> staging -> normalised tables. Portable SQL (tested in SQLite).
-- Step 0 (outside SQL): load hotel_bookings.csv into stg_bookings_raw.
--   PostgreSQL:  \copy stg_bookings_raw FROM 'hotel_bookings.csv' CSV HEADER
--                (COPY keeps the text 'None' in loyalty tier; only an empty cell becomes NULL, so DQ7 does not bite)
--   Python/pandas: read_csv(..., keep_default_na=False, na_values=[''])   <- DQ7
-- Re-runnable: the staging table is dropped and recreated, and the load below is one transaction that empties the targets first.
-- Dirty rows are not deleted: they are logged in dq_issues and kept out of the clean tables.
-- =====================================================================================

DROP TABLE IF EXISTS stg_bookings_raw;
CREATE TABLE stg_bookings_raw (
  booking_id INTEGER, customer_id INTEGER, customer_name VARCHAR(50), customer_segment VARCHAR(12),
  customer_signup_date DATE, customer_home_city VARCHAR(40), customer_loyalty_tier VARCHAR(10),
  property_id INTEGER, property_name VARCHAR(60), property_city VARCHAR(40), property_star_rating SMALLINT,
  property_type VARCHAR(20), property_total_rooms SMALLINT, booking_date DATE, checkin_date DATE, checkout_date DATE,
  room_type VARCHAR(10), num_rooms SMALLINT, nights SMALLINT, booking_channel VARCHAR(20), adr DECIMAL(10,2),
  discount_amount DECIMAL(10,2), coupon_code VARCHAR(20), total_amount DECIMAL(12,2), payment_method VARCHAR(20),
  booking_status VARCHAR(10),
  review_rating DECIMAL(4,1),   -- the CSV writes ratings as 6.0, which PostgreSQL will not read into SMALLINT; cast on the way into reviews
  review_date DATE
);
-- (rows are loaded here)
-- ---- everything below runs as ONE transaction and starts by clearing the target tables (children first),
-- ---- so re-running the load gives the same result instead of duplicate-key errors or doubled rows.
BEGIN;
DELETE FROM reviews;
DELETE FROM bookings;
DELETE FROM dq_issues;
DELETE FROM properties;
DELETE FROM customers;

-- 1. dimensions (attributes were verified to be identical on every row of a given id)
INSERT INTO customers (customer_id, customer_name, customer_segment, signup_date, home_city, loyalty_tier)
SELECT DISTINCT customer_id, customer_name, customer_segment, customer_signup_date, customer_home_city, customer_loyalty_tier
FROM stg_bookings_raw;

INSERT INTO properties (property_id, property_name, property_city, star_rating, property_type, total_rooms)
SELECT DISTINCT property_id, property_name, property_city, property_star_rating, property_type, property_total_rooms
FROM stg_bookings_raw;

-- 2. audit log of every data-quality rule violation
INSERT INTO dq_issues (booking_id, rule_id, action)
SELECT booking_id, 'DQ1', 'booking excluded' FROM stg_bookings_raw WHERE checkout_date <= checkin_date;

INSERT INTO dq_issues (booking_id, rule_id, action)
SELECT s.booking_id, 'DQ2', 'booking excluded'
FROM stg_bookings_raw s JOIN customers c ON c.customer_id = s.customer_id
WHERE s.booking_date < c.signup_date;

INSERT INTO dq_issues (booking_id, rule_id, action)
SELECT booking_id, 'DQ3', 'booking excluded' FROM stg_bookings_raw WHERE num_rooms < 1;

INSERT INTO dq_issues (booking_id, rule_id, action)
SELECT booking_id, 'DQ5', 'review dropped' FROM stg_bookings_raw
WHERE booking_status = 'Cancelled' AND review_rating IS NOT NULL;

-- 3. clean bookings only (blank and 'NONE' coupons both become NULL)
INSERT INTO bookings (booking_id, customer_id, property_id, booking_date, checkin_date, checkout_date, room_type, num_rooms,
                      nights, booking_channel, adr, discount_amount, coupon_code, total_amount, payment_method, booking_status)
SELECT s.booking_id, s.customer_id, s.property_id, s.booking_date, s.checkin_date, s.checkout_date, s.room_type, s.num_rooms,
       s.nights, s.booking_channel, s.adr, s.discount_amount, NULLIF(NULLIF(s.coupon_code, ''), 'NONE'), s.total_amount,
       s.payment_method, s.booking_status
FROM stg_bookings_raw s
WHERE NOT EXISTS (SELECT 1 FROM dq_issues d WHERE d.booking_id = s.booking_id AND d.action = 'booking excluded');

-- 4. reviews: only for loaded, non-cancelled bookings; scale follows the customer segment (DQ6)
INSERT INTO reviews (booking_id, review_rating, rating_scale, review_date)
SELECT s.booking_id, CAST(s.review_rating AS SMALLINT), CASE WHEN c.customer_segment = 'Corporate' THEN 10 ELSE 5 END, s.review_date
FROM stg_bookings_raw s
JOIN bookings  b ON b.booking_id  = s.booking_id
JOIN customers c ON c.customer_id = s.customer_id
WHERE s.review_rating IS NOT NULL AND s.booking_status <> 'Cancelled';

COMMIT;
