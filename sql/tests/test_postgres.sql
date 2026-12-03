-- =====================================================================================
-- PostgreSQL test for schema.sql + triggers_postgres.sql
-- Run on an EMPTY database (PostgreSQL 11 or newer):
--     createdb hotel_test
--     psql -d hotel_test -f sql/schema.sql -f sql/triggers_postgres.sql -f sql/tests/test_postgres.sql
-- Every line starting with PASS or FAIL comes from a RAISE NOTICE. Expected: 14 PASS, 0 FAIL
-- (checks 1 to 9 were run on PostgreSQL 18.6; checks 10 to 14, the UPDATE and parent-side paths, are run by CI).
-- NOTE: this script mirrors the constraint tests in src/staylens/analysis/sql_verify.py and
-- tests/test_sqlite_triggers.py (it covers the rule_id rules only).
-- =====================================================================================

-- clean rows used as parents
INSERT INTO customers  VALUES (1, 'Test Guest', 'Corporate', '2024-03-01', 'Delhi', 'None');   -- DQ7: tier 'None' is accepted
INSERT INTO properties VALUES (1, 'Test Inn', 'Goa', 4, 'Luxury', 50);

DO $$
BEGIN
  -- control: a clean booking is accepted (booking after signup, checkout after checkin, rooms >= 1)
  INSERT INTO bookings (booking_id, customer_id, property_id, booking_date, checkin_date, checkout_date,
                        room_type, num_rooms, nights, booking_channel, adr, discount_amount, coupon_code,
                        total_amount, payment_method, booking_status)
  VALUES (1, 1, 1, '2024-03-10', '2024-04-01', '2024-04-03', 'Standard', 1, 2, 'OTA', 1000, 0, NULL, 2000, 'UPI', 'Completed');
  INSERT INTO bookings (booking_id, customer_id, property_id, booking_date, checkin_date, checkout_date,
                        room_type, num_rooms, nights, booking_channel, adr, discount_amount, coupon_code,
                        total_amount, payment_method, booking_status)
  VALUES (2, 1, 1, '2024-03-10', '2024-05-01', '2024-05-03', 'Standard', 1, 2, 'OTA', 1000, 0, NULL, 2000, 'UPI', 'Cancelled');
  RAISE NOTICE 'PASS control: clean bookings accepted';
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'FAIL control: clean booking rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ1: checkout not after checkin
  INSERT INTO bookings VALUES (3, 1, 1, '2024-03-10', '2024-04-01', '2024-04-01', 'Standard', 1, 1, 'OTA', 1000, 0, NULL, 1000, 'UPI', 'Completed');
  RAISE NOTICE 'FAIL DQ1: invalid stay accepted';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS DQ1: invalid stay rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ2: booking dated before customer signup (trigger)
  INSERT INTO bookings VALUES (4, 1, 1, '2024-02-01', '2024-04-01', '2024-04-03', 'Standard', 1, 2, 'OTA', 1000, 0, NULL, 2000, 'UPI', 'Completed');
  RAISE NOTICE 'FAIL DQ2: booking before signup accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ2: booking before signup rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ3: zero rooms
  INSERT INTO bookings VALUES (5, 1, 1, '2024-03-10', '2024-04-01', '2024-04-03', 'Standard', 0, 2, 'OTA', 1000, 0, NULL, 0, 'UPI', 'Completed');
  RAISE NOTICE 'FAIL DQ3: zero rooms accepted';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS DQ3: zero rooms rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ4 (a): same name + same city again
  INSERT INTO properties VALUES (2, 'Test Inn', 'Goa', 3, 'Budget', 20);
  RAISE NOTICE 'FAIL DQ4a: duplicate name+city accepted';
EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'PASS DQ4a: duplicate name+city rejected';
END $$;

DO $$ BEGIN   -- DQ4 (b): same name in a different city is allowed
  INSERT INTO properties VALUES (3, 'Test Inn', 'Pune', 3, 'Budget', 20);
  RAISE NOTICE 'PASS DQ4b: same name in another city accepted';
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'FAIL DQ4b: rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ5 (a): review on a Cancelled booking (trigger)
  INSERT INTO reviews VALUES (2, 8, 10, '2024-05-10');
  RAISE NOTICE 'FAIL DQ5: review on Cancelled booking accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ5: review on Cancelled booking rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ5 (b) + DQ6: a Corporate 1-10 rating on a Completed booking is accepted
  INSERT INTO reviews VALUES (1, 8, 10, '2024-04-10');
  RAISE NOTICE 'PASS DQ6a: rating 8 on a 10-point scale accepted';
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'FAIL DQ6a: rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ6 (b): rating above its own scale
  INSERT INTO bookings VALUES (6, 1, 1, '2024-03-11', '2024-06-01', '2024-06-03', 'Standard', 1, 2, 'OTA', 1000, 0, NULL, 2000, 'UPI', 'Completed');
  INSERT INTO reviews  VALUES (6, 8, 5, '2024-06-10');
  RAISE NOTICE 'FAIL DQ6b: rating 8 on a 5-point scale accepted';
EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS DQ6b: rating above its scale rejected (%)', SQLERRM;
END $$;

-- ---- checks 10 to 14: UPDATE paths and parent-side triggers. State here: booking 1 Completed with a review,
-- ---- booking 2 Cancelled, customer 1 signed up 2024-03-01, booking dates 2024-03-10.
DO $$ BEGIN   -- DQ2 on UPDATE: move an existing booking to before signup
  UPDATE bookings SET booking_date = '2024-02-01' WHERE booking_id = 1;
  RAISE NOTICE 'FAIL DQ2u: update to a pre-signup booking date accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ2u: update to a pre-signup booking date rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ2 parent side: move the signup date after existing bookings
  UPDATE customers SET signup_date = '2024-04-01' WHERE customer_id = 1;
  RAISE NOTICE 'FAIL DQ2p: signup moved after an existing booking accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ2p: signup moved after an existing booking rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ5 parent side: cancel a booking that already has a review
  UPDATE bookings SET booking_status = 'Cancelled' WHERE booking_id = 1;
  RAISE NOTICE 'FAIL DQ5p: cancelling a reviewed booking accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ5p: cancelling a reviewed booking rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- DQ5 on UPDATE: re-point an existing review at a Cancelled booking
  UPDATE reviews SET booking_id = 2 WHERE booking_id = 1;
  RAISE NOTICE 'FAIL DQ5u: review moved onto a Cancelled booking accepted';
EXCEPTION WHEN raise_exception THEN RAISE NOTICE 'PASS DQ5u: review moved onto a Cancelled booking rejected (%)', SQLERRM;
END $$;

DO $$ BEGIN   -- control: a legitimate status change on a booking without a review is accepted
  UPDATE bookings SET booking_status = 'No-Show' WHERE booking_id = 2;
  RAISE NOTICE 'PASS control2: status change on an unreviewed booking accepted';
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'FAIL control2: rejected (%)', SQLERRM;
END $$;
