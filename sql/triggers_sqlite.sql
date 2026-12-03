-- Cross-table rules that a CHECK cannot express (a CHECK may only see its own row).
-- Re-runnable: each trigger is dropped (IF EXISTS) before it is created.
-- SQLite version (tested by src/staylens/analysis/sql_verify.py and tests/test_sqlite_triggers.py).
-- SQLite has no "BEFORE INSERT OR UPDATE", so each rule has one trigger per event. Every rule is enforced from BOTH
-- sides: changing the child row and changing the parent row are both blocked.

-- DQ2: a booking may not be dated before the customer signed up.
DROP TRIGGER IF EXISTS trg_dq2_booking_before_signup;
CREATE TRIGGER trg_dq2_booking_before_signup
BEFORE INSERT ON bookings
WHEN NEW.booking_date < (SELECT signup_date FROM customers WHERE customer_id = NEW.customer_id)
BEGIN
  SELECT RAISE(ABORT, 'DQ2: booking_date is before the customer signup_date');
END;

DROP TRIGGER IF EXISTS trg_dq2_booking_before_signup_upd;
CREATE TRIGGER trg_dq2_booking_before_signup_upd
BEFORE UPDATE ON bookings
WHEN NEW.booking_date < (SELECT signup_date FROM customers WHERE customer_id = NEW.customer_id)
BEGIN
  SELECT RAISE(ABORT, 'DQ2: booking_date is before the customer signup_date');
END;

-- DQ2, parent side: moving signup_date later must not strand existing bookings before it.
DROP TRIGGER IF EXISTS trg_dq2_signup_after_booking;
CREATE TRIGGER trg_dq2_signup_after_booking
BEFORE UPDATE OF signup_date ON customers
WHEN EXISTS (SELECT 1 FROM bookings WHERE customer_id = NEW.customer_id AND booking_date < NEW.signup_date)
BEGIN
  SELECT RAISE(ABORT, 'DQ2: signup_date is after an existing booking of this customer');
END;

-- DQ5: a Cancelled booking cannot carry a review.
DROP TRIGGER IF EXISTS trg_dq5_review_on_cancelled;
CREATE TRIGGER trg_dq5_review_on_cancelled
BEFORE INSERT ON reviews
WHEN (SELECT booking_status FROM bookings WHERE booking_id = NEW.booking_id) = 'Cancelled'
BEGIN
  SELECT RAISE(ABORT, 'DQ5: a Cancelled booking cannot carry a review');
END;

DROP TRIGGER IF EXISTS trg_dq5_review_on_cancelled_upd;
CREATE TRIGGER trg_dq5_review_on_cancelled_upd
BEFORE UPDATE ON reviews
WHEN (SELECT booking_status FROM bookings WHERE booking_id = NEW.booking_id) = 'Cancelled'
BEGIN
  SELECT RAISE(ABORT, 'DQ5: a Cancelled booking cannot carry a review');
END;

-- DQ5, parent side: a booking that already has a review cannot be changed to Cancelled.
DROP TRIGGER IF EXISTS trg_dq5_cancel_with_review;
CREATE TRIGGER trg_dq5_cancel_with_review
BEFORE UPDATE OF booking_status ON bookings
WHEN NEW.booking_status = 'Cancelled' AND EXISTS (SELECT 1 FROM reviews WHERE booking_id = NEW.booking_id)
BEGIN
  SELECT RAISE(ABORT, 'DQ5: a booking with a review cannot become Cancelled');
END;
