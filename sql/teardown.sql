-- =====================================================================================
-- Full reset: removes every table this project creates (children first). DESTROYS ALL DATA.
-- Dropping a table also drops its indexes and triggers. PostgreSQL trigger functions are replaced, not dropped,
-- by sql/triggers_postgres.sql (CREATE OR REPLACE), so they need no cleanup here.
-- Rebuild:  teardown.sql -> schema.sql -> triggers_<dialect>.sql -> staging load -> etl_load.sql
-- =====================================================================================
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS bookings;
DROP TABLE IF EXISTS properties;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS dq_issues;
DROP TABLE IF EXISTS stg_bookings_raw;
