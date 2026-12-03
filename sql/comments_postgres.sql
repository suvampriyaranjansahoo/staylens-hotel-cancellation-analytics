-- =====================================================================================
-- In-database data dictionary (PostgreSQL). COMMENT ON is idempotent: running this twice changes nothing.
-- Read it back with:  \d+ bookings   or   SELECT obj_description('bookings'::regclass);
-- SQLite has no COMMENT ON; the same text is in docs/DATA_DICTIONARY.md. tests/test_sql_files.py fails if a table or
-- column in schema.sql has no comment here.
-- Apply after schema.sql:  psql -v ON_ERROR_STOP=1 -f sql/schema.sql -f sql/triggers_postgres.sql -f sql/comments_postgres.sql
-- =====================================================================================

COMMENT ON TABLE customers IS 'One row per customer. Attributes were verified identical on every booking row of a given customer_id.';
COMMENT ON COLUMN customers.customer_id IS 'Source system customer key.';
COMMENT ON COLUMN customers.customer_name IS 'Pseudonymous label such as Customer_424 in the supplied extract; provenance unconfirmed.';
COMMENT ON COLUMN customers.customer_segment IS 'Individual, Group or Corporate. Corporate reviews use a 10-point scale (DQ6).';
COMMENT ON COLUMN customers.signup_date IS 'Date the customer signed up. A booking may not precede it (DQ2, enforced by trigger).';
COMMENT ON COLUMN customers.home_city IS 'Customer home city (not the property city).';
COMMENT ON COLUMN customers.loyalty_tier IS 'None, Silver, Gold or Platinum. The text None is a real tier, not a missing value (DQ7).';

COMMENT ON TABLE properties IS 'One row per hotel. Name alone is not unique (four names exist in two cities); name + city is (DQ4).';
COMMENT ON COLUMN properties.property_id IS 'Source system property key. Always group by this, never by name (DQ4).';
COMMENT ON COLUMN properties.property_name IS 'Hotel name; not unique across cities.';
COMMENT ON COLUMN properties.property_city IS 'City where the property is located.';
COMMENT ON COLUMN properties.star_rating IS 'Star rating, 1 to 5.';
COMMENT ON COLUMN properties.property_type IS 'Budget, Mid-Range, Premium or Luxury.';
COMMENT ON COLUMN properties.total_rooms IS 'Room inventory of the property; must be positive.';

COMMENT ON TABLE bookings IS 'Clean bookings only: rows failing DQ1 (invalid stay), DQ2 (booked before signup) or DQ3 (zero rooms) are logged in dq_issues and not loaded.';
COMMENT ON COLUMN bookings.booking_id IS 'Source system booking key.';
COMMENT ON COLUMN bookings.customer_id IS 'Foreign key to customers.';
COMMENT ON COLUMN bookings.property_id IS 'Foreign key to properties.';
COMMENT ON COLUMN bookings.booking_date IS 'Date the booking was made; not after check-in.';
COMMENT ON COLUMN bookings.checkin_date IS 'First night of the stay. Cancellation analysis uses the month of this date.';
COMMENT ON COLUMN bookings.checkout_date IS 'Departure date; must be after check-in (DQ1).';
COMMENT ON COLUMN bookings.room_type IS 'Standard, Deluxe or Suite.';
COMMENT ON COLUMN bookings.num_rooms IS 'Rooms booked; at least 1 (DQ3).';
COMMENT ON COLUMN bookings.nights IS 'Length of stay in nights; equals checkout minus check-in on every loaded row.';
COMMENT ON COLUMN bookings.booking_channel IS 'Direct Website, OTA, Travel Agent or Corporate Portal.';
COMMENT ON COLUMN bookings.adr IS 'Average daily rate per room, in the extract''s currency (assumed INR; unconfirmed).';
COMMENT ON COLUMN bookings.discount_amount IS 'Total discount applied; positive exactly when a coupon was used.';
COMMENT ON COLUMN bookings.coupon_code IS 'NULL means no coupon (the CSV used both blank and the text NONE).';
COMMENT ON COLUMN bookings.total_amount IS 'adr * nights * num_rooms - discount_amount (checked to 0.01). Realised revenue only when booking_status is Completed (DQ8).';
COMMENT ON COLUMN bookings.payment_method IS 'Credit Card, Debit Card, UPI or Net Banking.';
COMMENT ON COLUMN bookings.booking_status IS 'Completed, Cancelled or No-Show. Only Completed counts as realised revenue (DQ8); cancellation rate = Cancelled / all loaded bookings.';

COMMENT ON TABLE reviews IS 'At most one review per booking. Reviews on Cancelled bookings are rejected by trigger (DQ5).';
COMMENT ON COLUMN reviews.booking_id IS 'Primary key and foreign key to bookings (1:1, optional).';
COMMENT ON COLUMN reviews.review_rating IS 'Rating as given, on the scale in rating_scale.';
COMMENT ON COLUMN reviews.rating_scale IS '5 for Individual and Group customers, 10 for Corporate (DQ6). Normalise to 5 by rating * 5 / rating_scale.';
COMMENT ON COLUMN reviews.review_date IS 'Date the review was written.';

COMMENT ON TABLE dq_issues IS 'Audit trail of what the load step excluded or dropped and why, so nothing is discarded silently.';
COMMENT ON COLUMN dq_issues.booking_id IS 'Booking in the supplied extract (not necessarily present in bookings).';
COMMENT ON COLUMN dq_issues.rule_id IS 'DQ1, DQ2, DQ3 or DQ5; see docs/DATA_DICTIONARY.md.';
COMMENT ON COLUMN dq_issues.action IS 'booking excluded, or review dropped.';
