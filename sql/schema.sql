-- =====================================================================================
-- Hotel bookings: normalised schema (3NF)            Part 3 · SQL
-- Dialect: ANSI SQL. Executed and tested in SQLite 3.45; written to run unchanged in PostgreSQL.
-- (SQLite only: run  PRAGMA foreign_keys = ON;  before loading, otherwise FOREIGN KEYs are not enforced.)
-- Re-runnable: every CREATE uses IF NOT EXISTS, so running this file twice changes nothing and never deletes data.
--   Full reset (destroys all data): run sql/teardown.sql first.
-- Real column names from the CSV are kept (note: checkin_date, not check_in_date).
-- Type sizing comes from the data: longest customer_name 12 chars, longest property_name 18 chars,
-- adr max 63,851.46, total_amount max 9,25,274.70, discount max 1,74,504.11, nights max 7, rooms max 5, 200 rooms/property.
-- =====================================================================================

CREATE TABLE IF NOT EXISTS customers (
  customer_id       INTEGER       PRIMARY KEY,
  customer_name     VARCHAR(50)   NOT NULL,
  customer_segment  VARCHAR(12)   NOT NULL
                    CHECK (customer_segment IN ('Individual', 'Group', 'Corporate')),
  signup_date       DATE          NOT NULL,
  home_city         VARCHAR(40)   NOT NULL,
  loyalty_tier      VARCHAR(10)   NOT NULL                -- 'None' is a real value (DQ7), so NOT NULL is correct
                    CHECK (loyalty_tier IN ('None', 'Silver', 'Gold', 'Platinum'))
);

CREATE TABLE IF NOT EXISTS properties (
  property_id       INTEGER       PRIMARY KEY,
  property_name     VARCHAR(60)   NOT NULL,
  property_city     VARCHAR(40)   NOT NULL,
  star_rating       SMALLINT      NOT NULL CHECK (star_rating BETWEEN 1 AND 5),
  property_type     VARCHAR(20)   NOT NULL
                    CHECK (property_type IN ('Budget', 'Mid-Range', 'Premium', 'Luxury')),
  total_rooms       SMALLINT      NOT NULL CHECK (total_rooms > 0),
  -- DQ4: a name alone is NOT unique (4 names exist in 2 cities each); name + city is.
  CONSTRAINT uq_property_name_city UNIQUE (property_name, property_city)
);

CREATE TABLE IF NOT EXISTS bookings (
  booking_id        INTEGER       PRIMARY KEY,
  customer_id       INTEGER       NOT NULL REFERENCES customers (customer_id),
  property_id       INTEGER       NOT NULL REFERENCES properties (property_id),
  booking_date      DATE          NOT NULL,
  checkin_date      DATE          NOT NULL,
  checkout_date     DATE          NOT NULL,
  room_type         VARCHAR(10)   NOT NULL CHECK (room_type IN ('Standard', 'Deluxe', 'Suite')),
  num_rooms         SMALLINT      NOT NULL CHECK (num_rooms >= 1),                      -- DQ3: zero rooms is an error
  nights            SMALLINT      NOT NULL CHECK (nights >= 1),
  booking_channel   VARCHAR(20)   NOT NULL
                    CHECK (booking_channel IN ('Direct Website', 'OTA', 'Travel Agent', 'Corporate Portal')),
  adr               DECIMAL(10,2) NOT NULL CHECK (adr > 0),                              -- money: exact decimals, never FLOAT
  discount_amount   DECIMAL(10,2) NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
  coupon_code       VARCHAR(20),                                                         -- NULL = no coupon (CSV used both '' and 'NONE')
  total_amount      DECIMAL(12,2) NOT NULL CHECK (total_amount >= 0),
  payment_method    VARCHAR(20)   NOT NULL
                    CHECK (payment_method IN ('Credit Card', 'Debit Card', 'UPI', 'Net Banking')),
  booking_status    VARCHAR(10)   NOT NULL CHECK (booking_status IN ('Completed', 'Cancelled', 'No-Show')),
  -- DQ1: the rule-driven CHECK. A stay must end after it starts.
  CONSTRAINT ck_stay_dates CHECK (checkout_date > checkin_date),
  CONSTRAINT ck_booking_before_stay CHECK (booking_date <= checkin_date),
  -- The pricing identity used as a check: total = adr * nights * rooms - discount.
  CONSTRAINT ck_total_identity CHECK (ABS(total_amount - (adr * nights * num_rooms - discount_amount)) <= 0.01),
  -- Coupon and discount move together (true on every row of the file).
  CONSTRAINT ck_coupon_discount CHECK ((coupon_code IS NULL AND discount_amount = 0)
                                    OR (coupon_code IS NOT NULL AND discount_amount > 0))
);

-- One review per booking (1:1, optional). rating_scale is stored so DQ6 is explicit, not implied by segment.
CREATE TABLE IF NOT EXISTS reviews (
  booking_id        INTEGER       PRIMARY KEY REFERENCES bookings (booking_id),
  review_rating     SMALLINT      NOT NULL,
  rating_scale      SMALLINT      NOT NULL CHECK (rating_scale IN (5, 10)),             -- DQ6: 5 for Individual/Group, 10 for Corporate
  review_date       DATE          NOT NULL,
  CONSTRAINT ck_rating_within_scale CHECK (review_rating BETWEEN 1 AND rating_scale)
);

-- Audit trail: what the load step excluded or dropped, and why.
CREATE TABLE IF NOT EXISTS dq_issues (
  booking_id        INTEGER       NOT NULL,
  rule_id          VARCHAR(4)    NOT NULL,
  action            VARCHAR(30)   NOT NULL CHECK (action IN ('booking excluded', 'review dropped')),
  PRIMARY KEY (booking_id, rule_id)
);

-- ------------------------------------------------------------------------------------- indexes
-- (1) A-Q1: filter Completed, group by property_id, SUM(total_amount). Partial + total_amount as 2nd key
--     = the index alone answers the query (covering), and it skips the ~22% non-Completed rows.
CREATE INDEX IF NOT EXISTS ix_bookings_prop_completed ON bookings (property_id, total_amount)
  WHERE booking_status = 'Completed';

-- (2) A-Q2: LAG() OVER (PARTITION BY customer_id ORDER BY checkin_date). Rows come out already sorted.
--     Also the missing index on the customer_id foreign key (PostgreSQL does not create one automatically).
CREATE INDEX IF NOT EXISTS ix_bookings_cust_checkin ON bookings (customer_id, checkin_date);

-- Deliberately NOT indexed: properties.property_city (60 rows: a scan is cheaper than an index),
-- booking_status alone (3 values, low selectivity; handled by the partial index above).
-- UNIQUE (property_name, property_city) already creates its own index.
