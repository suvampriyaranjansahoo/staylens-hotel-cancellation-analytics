"""Regenerate the two documents that must never drift from the data:

  results/README.md        catalogue of every generated table / figure (producer, grain, shape, columns)
  docs/DATA_DICTIONARY.md  raw columns (type, nulls, range profiled from the CSV), derived columns, database tables

Run:  python tools/build_docs.py      (or: make docs)
Column names, shapes and ranges are read from the files themselves. Only the plain-English descriptions below are typed,
and the script stops with an error if a results file has no description, so new outputs cannot go undocumented.
"""
import glob, os, re, sys
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = lambda *p: os.path.join(ROOT, *p)
CSV = R('data', 'raw', 'hotel_bookings.csv')

# --------------------------------------------------------------------------------------------- results catalogue
CATALOGUE = {
 'results/data/data_quality_log.csv': ('data_quality.py', 'One row per data-quality rule: rows flagged, treatment, share of the supplied rows.'),
 'results/data/hotel_bookings_clean.csv': ('data_quality.py', 'One row per supplied booking (all rows kept) plus derived columns and DQ flags; `valid_strict` is the analysis set. Git-ignored (row-level data).'),
 'results/data/test_summary.json': ('tools/record_tests.py', 'Pass/fail counts of the last `make test`; read by the report builder. Git-ignored.'),
 'results/data/postgres_verification.json': ('tools/verify_postgres.py', 'Record of the real-data PostgreSQL run: server version, table counts and every check against pandas. Made by `make pg-verify` against a live server; not part of `make all`.'),
 'results/data/hotel_bookings.sqlite': ('sql_verify.py', 'Normalised SQLite database built from the CSV. Git-ignored.'),
 'results/tables/q1_dimension_ranking.csv': ('cancellation_drivers.py', 'One row per candidate driver (city, channel, lead band, ...): rate spread and Cramér\'s V.'),
 'results/tables/q1_city_month_rate_pct.csv': ('cancellation_drivers.py', 'Cancellation rate (%) by property city x check-in month.'),
 'results/tables/q1_city_month_n.csv': ('cancellation_drivers.py', 'Booking counts behind the city x month rates.'),
 'results/tables/q1_channel_by_lead.csv': ('cancellation_drivers.py', 'Cancellation rate by booking channel x lead-time group.'),
 'results/tables/q2_all_city_month_slices.csv': ('cancellation_drivers.py', 'Every city x month slice with count, cancels, rate and share of all cancellations.'),
 'results/tables/q2_top3_by_rate.csv': ('cancellation_drivers.py', 'Three highest-rate city-month slices.'),
 'results/tables/q2_top3_by_count.csv': ('cancellation_drivers.py', 'Largest slices by number of cancellations, plus the excess over the platform rate.'),
 'results/tables/q3_slice_by_channel.csv': ('cancellation_drivers.py', 'Goa Jun-Aug slice compared with other Goa months and the rest, by channel.'),
 'results/tables/q3_slice_by_lead.csv': ('cancellation_drivers.py', 'Same comparison by lead-time group.'),
 'results/tables/q3_four_cell.csv': ('cancellation_drivers.py', 'Goa/other x Jun-Aug/other four-cell table with Wilson intervals.'),
 'results/tables/q3_month_profile_goa_vs_others.csv': ('cancellation_drivers.py', 'Monthly cancellation rate, Goa vs all other cities.'),
 'results/tables/q3_hypothesis_tests.csv': ('cancellation_drivers.py', 'Hypotheses for the Goa slice with the share of the gap each explains.'),
 'results/tables/q4_rate_by_lead_value.csv': ('intervention_sizing.py', 'Cancellation rate by lead-time value band.'),
 'results/tables/q4_channel_by_long.csv': ('intervention_sizing.py', 'Channel x (lead >= 40 days) counts and rates.'),
 'results/tables/q4_headline_scenarios.csv': ('intervention_sizing.py', 'Low/mid/high scenarios: share of the OTA-vs-Direct gap captured, demand lost, cancellations removed. Sensitivities, not forecasts.'),
 'results/tables/q4_sensitivity_grid.csv': ('intervention_sizing.py', 'Platform-rate effect across capture x demand-loss assumptions.'),
 'results/tables/q4_roadmap.csv': ('intervention_sizing.py', 'Four candidate levers with size, rate, benchmark and excess cancellations.'),
 'results/tables/q4_goa_by_property.csv': ('intervention_sizing.py', 'Goa Jun-Aug concentration by property.'),
 'results/tables/q4_sensitivity.csv': ('intervention_sizing.py', 'Headline metrics under raw / core / strict populations.'),
 'results/tables/q4_pilot_power.csv': ('intervention_sizing.py', 'Pilot sample size per arm and weeks to complete at historical volume.'),
 'results/tables/q4_pilot_mde.csv': ('intervention_sizing.py', 'Minimum detectable effect per arm for the pilot tests.'),
 'results/tables/q4_lever_scorecard.csv': ('scorecard.py', 'Multi-criteria ranking of the four levers, with weight-set sensitivity.'),
 'results/tables/q5_ota_gap_stability.csv': ('robustness.py', 'OTA-minus-Direct (40+ days) gap by stratum (halves, cities, excluding Goa peak) with intervals.'),
 'results/tables/q5_ota_gap_monthly.csv': ('robustness.py', 'The same gap by check-in month.'),
 'results/tables/q5_ota_gap_summary.csv': ('robustness.py', 'Key/value summary: city-adjusted odds ratio, interaction p-value, city sign counts.'),
 'results/tables/q6_weekly_control_chart.csv': ('tools/monitor_check.py', 'Weekly platform cancellation rate with 3-sigma p-chart limits and flag (prototype; in-sample baseline).'),
 'results/weather/results.csv': ('src/staylens/weather/impact.py', 'Exposure (heavy rain / hot / cold) x outcome x scope: rates, risk difference, Newcombe CI, Fisher p, Holm p.'),
 'results/weather/cluster_robustness.csv': ('src/staylens/weather/impact.py', 'Date-cluster bootstrap CI and cluster-robust odds ratio per scope, with a plain-language verdict.'),
 'results/weather/model_summary.csv': ('src/staylens/weather/impact.py', 'Key/value: adjusted odds ratios, attributable cancellations, Goa Jun-Aug check.'),
 'results/weather/dose_response.csv': ('src/staylens/weather/impact.py', 'Cancellation rate by rainfall-intensity class and city.'),
 'results/weather/weather_daily.csv': ('src/staylens/weather/impact.py', 'ERA5 daily precipitation and max temperature per city (from the committed cache).'),
 'results/weather/bookings_with_weather.csv': ('src/staylens/weather/impact.py', 'Bookings matched to weather (row-level). Git-ignored.'),
 'results/weather/insight_draft.md': ('src/staylens/weather/impact.py', 'Auto-drafted weather narrative. Git-ignored; docs/WEATHER_INSIGHT.md is the reviewed text.'),
 'results/figures/fig01_landscape.png': ('cancellation_drivers.py', 'City x month cancellation heatmap.'),
 'results/figures/fig02_diagnosis.png': ('cancellation_drivers.py', 'Diagnosis of the Goa Jun-Aug slice (descriptive; not a causal estimate).'),
 'results/figures/fig03_rate-vs-volume.png': ('cancellation_drivers.py', 'Rate vs volume for each city-month slice.'),
 'results/figures/fig04_path-to-5pp.png': ('intervention_sizing.py', 'Recommendation sizing: lever sizes and the non-overlapping roadmap against the 5 pp target.'),
 'results/figures/fig04a_recommendation-sizing.png': ('intervention_sizing.py', 'Panel A of Figure 4 on its own: where the cancellations are (volume) against the worst-rate slice.'),
 'results/figures/fig04b_roadmap-appendix.png': ('intervention_sizing.py', 'Panel B of Figure 4 on its own: non-overlapping roadmap by lever and share of the benchmark gap closed.'),
 'results/weather/fig01_weather-vs-cancellations.png': ('src/staylens/weather/impact.py', 'Weather vs cancellation figure.'),
}


def results_readme():
    found = sorted(os.path.relpath(f, ROOT).replace(os.sep, '/') for f in glob.glob(R('results', '**', '*'), recursive=True)
                   if os.path.isfile(f) and not f.endswith('README.md') and 'MOCK' not in f)
    missing = [f for f in found if f not in CATALOGUE]
    if missing:
        sys.exit('tools/build_docs.py: add a description for new results files: ' + ', '.join(missing))
    out = ['# Results catalogue', '',
           'Generated by `tools/build_docs.py` (`make docs`); do not edit by hand. Everything here is produced by `make all`.',
           'Files marked *git-ignored* are row-level or large and are recreated locally.', '',
           '| File | Produced by | What it is | Shape (rows x cols) | Columns |', '|---|---|---|---|---|']
    for f in found:
        prod, desc = CATALOGUE[f]
        shape = cols = ''
        if f.endswith('.csv') and os.path.getsize(R(f)) < 5_000_000:
            d = pd.read_csv(R(f))
            shape = f'{len(d):,} x {d.shape[1]}'
            c = [str(x) for x in d.columns]
            cols = ', '.join(c[:8]) + (f', ... (+{len(c) - 8})' if len(c) > 8 else '')
        out.append(f'| `{f}` | {prod} | {desc} | {shape} | {cols} |')
    out += ['', '## Conventions', '',
            '- Rates in `q*` tables are proportions unless the column name ends `_pct` or `_pp` (percent / percentage points).',
            '- Analysis population = `valid_strict` (DQ1-DQ3 exclusions) unless a table says otherwise.',
            '- Weather tables cover Goa and Manali only; exposure is ERA5 precipitation on the check-in date.']
    open(R('results', 'README.md'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')


# --------------------------------------------------------------------------------------------- data dictionary
RAW_DEF = {
 'booking_id': 'Unique booking identifier (primary key).',
 'customer_id': 'Customer identifier; attributes are constant per id.',
 'customer_name': 'Label of the form `Customer_<id>`. Treat as personal data until the owner confirms it is pseudonymous.',
 'customer_segment': 'Individual, Group or Corporate. Decides the review rating scale (DQ6).',
 'customer_signup_date': 'Date the customer account was created.',
 'customer_home_city': 'Customer home city (not the stay city).',
 'customer_loyalty_tier': 'None, Silver, Gold or Platinum. The text `None` is a real tier, not a missing value (DQ7).',
 'property_id': 'Property identifier.', 'property_name': 'Property name (unique within city).',
 'property_city': 'City of the property (the stay location).', 'property_star_rating': 'Star rating of the property.',
 'property_type': 'Budget, Mid-Range, Premium or Luxury.', 'property_total_rooms': 'Rooms in the property.',
 'booking_date': 'Date the booking was made.', 'checkin_date': 'Stay start date. All values fall in one calendar year.',
 'checkout_date': 'Stay end date; must be after check-in (DQ1).', 'room_type': 'Standard, Deluxe or Suite.',
 'num_rooms': 'Rooms booked; 0 is invalid (DQ3).', 'nights': 'Nights stayed; should equal checkout - checkin.',
 'booking_channel': 'Direct Website, OTA, Travel Agent or Corporate Portal.',
 'adr': 'Average daily rate per room-night. Currency is not stated in the source (scripts format as INR).',
 'discount_amount': 'Discount applied to the booking, same currency as adr.',
 'coupon_code': 'Coupon used. Blank and `NONE` both mean no coupon.',
 'total_amount': 'adr x nights x rooms - discount (identity enforced in the schema; DQ3 rows break it).',
 'payment_method': 'Credit Card, Debit Card, UPI or Net Banking.',
 'booking_status': 'Completed, Cancelled or No-Show. Cancellation timestamp is not available.',
 'review_rating': 'Guest rating: 1-5 for Individual/Group, 1-10 for Corporate. Blank for most rows; 50 Cancelled rows carry one anyway (DQ5).',
 'review_date': 'Date the review was left.',
}
DERIVED = [
 ('f_invalid_stay', 'bool', 'DQ1: checkout_date <= checkin_date.'),
 ('f_book_pre_signup', 'bool', 'DQ2: booking_date < customer_signup_date.'),
 ('f_zero_rooms', 'bool', 'DQ3: num_rooms == 0.'),
 ('f_review_on_cxl', 'bool', 'DQ5: a review exists on a Cancelled booking.'),
 ('rating_scale', 'int', 'DQ6: 10 for Corporate, otherwise 5.'),
 ('rating_norm_5', 'float', 'DQ6: review_rating on a 5-point scale (rating x 5 / scale).'),
 ('lead_days', 'int', 'checkin_date - booking_date, in days.'),
 ('coupon_used', 'bool', 'True when coupon_code is neither blank nor `NONE`.'),
 ('f_review_pre_checkout', 'bool', 'Informational: review dated before checkout.'),
 ('valid_core', 'bool', 'Not DQ1 and not DQ3 (sensitivity population).'),
 ('valid_strict', 'bool', 'valid_core and not DQ2. **The analysis population.**'),
]


def staging_columns():
    s = open(R('sql', 'etl_load.sql'), encoding='utf-8').read()
    body = s.split('CREATE TABLE stg_bookings_raw (')[1].split(');')[0]
    return [m.group(1) for m in re.finditer(r'(?:^|,)\s*(\w+)\s+(?:INTEGER|VARCHAR|DATE|SMALLINT|DECIMAL)', body, flags=re.M)]


def profile(s):
    nulls = int(s.isna().sum())
    if pd.api.types.is_numeric_dtype(s): rng = f'{s.min():,.2f}'.rstrip('0').rstrip('.') + ' to ' + f'{s.max():,.2f}'.rstrip('0').rstrip('.')
    elif s.name.endswith('_date'): rng = f'{s.min()} to {s.max()}'
    else:
        u = sorted(s.dropna().astype(str).unique())
        rng = ', '.join(u) if len(u) <= 6 else f'{len(u)} distinct values'
    kind = 'date' if s.name.endswith('_date') else ('integer' if pd.api.types.is_integer_dtype(s) else 'decimal' if pd.api.types.is_float_dtype(s) else 'text')
    if s.name == 'review_rating': kind = 'integer'
    return kind, nulls, rng


def data_dictionary():
    cols = staging_columns()
    assert cols == list(RAW_DEF), 'RAW_DEF out of step with the staging table in sql/etl_load.sql'
    df = pd.read_csv(CSV, keep_default_na=False, na_values=[''])
    out = ['# Data dictionary', '',
           'Generated by `tools/build_docs.py` (`make docs`). Type, null count and range are profiled from `data/raw/hotel_bookings.csv`;',
           'definitions are working definitions inferred from the column names and **must be confirmed with the data owner** (see `data/README.md`).', '',
           f'## Raw file: {len(df):,} rows x {df.shape[1]} columns', '',
           '| # | Column | Type | Nulls | Observed range / values | Working definition |', '|---|---|---|---|---|---|']
    for i, c in enumerate(cols, 1):
        k, n, r = profile(df[c]); out.append(f'| {i} | `{c}` | {k} | {n:,} | {r} | {RAW_DEF[c]} |')
    out += ['', '## Derived columns (added by `src/staylens/analysis/data_quality.py` in `results/data/hotel_bookings_clean.csv`)', '',
            '| Column | Type | Definition |', '|---|---|---|'] + [f'| `{a}` | {b} | {c} |' for a, b, c in DERIVED]
    out += ['', '## Data-quality rules', '',
            '| Rule | Meaning | Treatment |', '|---|---|---|',
            '| DQ1 | checkout <= checkin | excluded everywhere |', '| DQ2 | booked before customer signup | excluded from `valid_strict`, kept in `valid_core` |',
            '| DQ3 | zero rooms | excluded everywhere |', '| DQ5 | review on a cancelled booking | rating ignored; booking kept |',
            '| DQ6 | Corporate ratings on a 10-point scale | normalised to 5 |', '| DQ7 | loyalty tier text `None` | kept as a real value |',
            '| DQ8 | non-Completed rows | excluded from realised revenue |']
    schema = open(R('sql', 'schema.sql'), encoding='utf-8').read()
    tabs = re.findall(r'CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);', schema, flags=re.S)
    out += ['', '## Database tables (`sql/schema.sql`)', '']
    for t, body in tabs:
        names = [m.group(1) for m in re.finditer(r'^\s{2}(\w+)\s+(?:INTEGER|VARCHAR|DATE|SMALLINT|DECIMAL)', body, flags=re.M)]
        out.append(f'- **{t}**: ' + ', '.join(f'`{n}`' for n in names))
    out += ['', 'Constraints (CHECKs, foreign keys, cross-table triggers) are documented inline in `sql/schema.sql` and the trigger files.']
    open(R('docs', 'DATA_DICTIONARY.md'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    results_readme(); data_dictionary(); print('wrote results/README.md and docs/DATA_DICTIONARY.md')
