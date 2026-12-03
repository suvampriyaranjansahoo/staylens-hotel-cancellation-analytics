-- =====================================================================================
-- Cross-table rules that a CHECK cannot express. PostgreSQL version.
-- STATUS: the first 9 checks in sql/tests/test_postgres.sql were run on PostgreSQL 18.6 (9 of 9 PASS).
--         The parent-side triggers below (marked "parent side") and checks 10 to 14 were added afterwards and are
--         exercised by the PostgreSQL job in .github/workflows/ci.yml.
-- Re-runnable: functions use CREATE OR REPLACE; each trigger is dropped (IF EXISTS) before it is created.
-- SQLite twin: sql/triggers_sqlite.sql (tested by tests/test_sqlite_triggers.py).
-- Every rule is enforced from both sides: changing the child row and changing the parent row are both blocked.
-- =====================================================================================

-- DQ2: a booking may not be dated before the customer signed up (child side: insert or update of a booking).
CREATE OR REPLACE FUNCTION dq2_booking_not_before_signup() RETURNS trigger AS $$
BEGIN
  IF NEW.booking_date < (SELECT signup_date FROM customers WHERE customer_id = NEW.customer_id) THEN
    RAISE EXCEPTION 'DQ2: booking_date % is before the customer signup_date', NEW.booking_date;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_dq2_booking_before_signup ON bookings;
CREATE TRIGGER trg_dq2_booking_before_signup
BEFORE INSERT OR UPDATE ON bookings
FOR EACH ROW EXECUTE FUNCTION dq2_booking_not_before_signup();

-- DQ2, parent side: moving signup_date later must not strand existing bookings before it.
CREATE OR REPLACE FUNCTION dq2_signup_not_after_bookings() RETURNS trigger AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM bookings WHERE customer_id = NEW.customer_id AND booking_date < NEW.signup_date) THEN
    RAISE EXCEPTION 'DQ2: signup_date % is after an existing booking of customer %', NEW.signup_date, NEW.customer_id;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_dq2_signup_after_booking ON customers;
CREATE TRIGGER trg_dq2_signup_after_booking
BEFORE UPDATE OF signup_date ON customers
FOR EACH ROW WHEN (NEW.signup_date IS DISTINCT FROM OLD.signup_date)
EXECUTE FUNCTION dq2_signup_not_after_bookings();

-- DQ5: a Cancelled booking cannot carry a review (child side: insert or update of a review).
CREATE OR REPLACE FUNCTION dq5_no_review_on_cancelled() RETURNS trigger AS $$
BEGIN
  IF (SELECT booking_status FROM bookings WHERE booking_id = NEW.booking_id) = 'Cancelled' THEN
    RAISE EXCEPTION 'DQ5: booking % is Cancelled and cannot carry a review', NEW.booking_id;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_dq5_review_on_cancelled ON reviews;
CREATE TRIGGER trg_dq5_review_on_cancelled
BEFORE INSERT OR UPDATE ON reviews
FOR EACH ROW EXECUTE FUNCTION dq5_no_review_on_cancelled();

-- DQ5, parent side: a booking that already has a review cannot be changed to Cancelled.
CREATE OR REPLACE FUNCTION dq5_no_cancel_with_review() RETURNS trigger AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM reviews WHERE booking_id = NEW.booking_id) THEN
    RAISE EXCEPTION 'DQ5: booking % has a review and cannot become Cancelled', NEW.booking_id;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_dq5_cancel_with_review ON bookings;
CREATE TRIGGER trg_dq5_cancel_with_review
BEFORE UPDATE OF booking_status ON bookings
FOR EACH ROW WHEN (NEW.booking_status = 'Cancelled' AND OLD.booking_status IS DISTINCT FROM 'Cancelled')
EXECUTE FUNCTION dq5_no_cancel_with_review();
