-- sql/queries/top_revenue_property_by_city.sql  (PostgreSQL syntax; src/staylens/analysis/sql_verify.py rewrites the date arithmetic for SQLite)
-- Source: normalised schema (schema.sql + etl_load.sql) unless the header below says otherwise.
-- Highest realized-revenue property in each city. Grouped by property_id (DQ4), never by property_name alone.
-- RANK() keeps ties, so two properties with exactly equal revenue would both be returned.
WITH revenue AS (
  SELECT p.property_city,
         p.property_id,
         p.property_name,
         SUM(b.total_amount) AS revenue
  FROM bookings b
  JOIN properties p ON p.property_id = b.property_id
  WHERE b.booking_status = 'Completed'                     -- DQ8: only Completed counts as realized
  GROUP BY p.property_city, p.property_id, p.property_name
),
ranked AS (
  SELECT property_city, property_id, property_name, revenue,
         RANK() OVER (PARTITION BY property_city ORDER BY revenue DESC) AS rnk
  FROM revenue
)
SELECT property_city, property_id, property_name, revenue
FROM ranked
WHERE rnk = 1
ORDER BY property_city;
