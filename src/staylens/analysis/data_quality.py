"""
Step 1: load, validate, flag and profile the booking data.
Run:  python -m staylens.analysis.data_quality [path/to/hotel_bookings.csv]
Outputs (written to results/data/):
  hotel_bookings_clean.csv   all 12,000 rows + flag columns (nothing is deleted)
  data_quality_log.csv       count per rule_id and rule applied

Structure (importable; importing has no side effects, tests/test_data_quality.py uses these functions):
  load_raw(path)            read the CSV the DQ7-safe way and parse dates
  validate_schema(df)       the data contract: columns, types, allowed values, ranges, null rules. Raises SchemaError
                            listing EVERY violation, so a changed extract fails loudly before any number is produced
  check_keys(df)            id uniqueness and "one id -> one set of attributes" (the premise of the 5-table schema)
  add_flags(df)             DQ1-DQ6 flags and derived columns (nothing is dropped)
  integrity_checks(df)      price identity and nights identity
  build_log(df, ...)        the data-quality log table
  main(csv)                 run all of it, write the two outputs, print the DQ findings
The contract is for the delivered extract; change EXPECTED_ROWS and the allowed sets here if the extract is refreshed.
"""
import os
import sys

import numpy as np
import pandas as pd

from staylens.paths import ROOT
OUT = os.path.join(ROOT, 'results', 'data')
EXPECTED_ROWS = 12000

DATES = ['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date']
COLUMNS = ['booking_id', 'customer_id', 'customer_name', 'customer_segment', 'customer_signup_date', 'customer_home_city',
           'customer_loyalty_tier', 'property_id', 'property_name', 'property_city', 'property_star_rating', 'property_type',
           'property_total_rooms', 'booking_date', 'checkin_date', 'checkout_date', 'room_type', 'num_rooms', 'nights',
           'booking_channel', 'adr', 'discount_amount', 'coupon_code', 'total_amount', 'payment_method', 'booking_status',
           'review_rating', 'review_date']
EXPECTED_COLS = len(COLUMNS)
ALLOWED = {   # same sets as the CHECK constraints in sql/schema.sql
    'customer_segment': {'Individual', 'Group', 'Corporate'},
    'customer_loyalty_tier': {'None', 'Silver', 'Gold', 'Platinum'},
    'property_type': {'Budget', 'Mid-Range', 'Premium', 'Luxury'},
    'room_type': {'Standard', 'Deluxe', 'Suite'},
    'booking_channel': {'Direct Website', 'OTA', 'Travel Agent', 'Corporate Portal'},
    'payment_method': {'Credit Card', 'Debit Card', 'UPI', 'Net Banking'},
    'booking_status': {'Completed', 'Cancelled', 'No-Show'},
}
# column -> (min, max); None = open. Bounds are the plausible range for the field, not the observed range.
# num_rooms and nights may be 0 in the raw file: those rows are DQ3 / DQ1 findings to be flagged, not schema errors.
RANGES = {'property_star_rating': (1, 5), 'property_total_rooms': (1, None), 'num_rooms': (0, None), 'nights': (0, None),
          'adr': (0, None), 'discount_amount': (0, None), 'total_amount': (0, None), 'review_rating': (1, 10)}
NOT_NULL = [c for c in COLUMNS if c not in ('coupon_code', 'review_rating', 'review_date')]


class SchemaError(ValueError):
    """The input does not match the contract. The message lists every violation found."""


def inr(x):
    """Indian digit grouping: 12,34,56,789.00"""
    s = f'{x:,.2f}'
    whole, dec = s.split('.')
    whole = whole.replace(',', '')
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head: parts.insert(0, head)
        whole = ','.join(parts + [tail])
    return f'Rs {whole}.{dec}'


# ---------------------------------------------------------------- 1. LOAD
def load_raw(path):
    """DQ7: 'None' is a real loyalty tier. keep_default_na=False stops pandas turning it into NaN;
    na_values=[''] still treats genuinely empty cells (coupon_code, review_rating, review_date) as missing.
    A malformed date raises, so a bad date stops the run."""
    df = pd.read_csv(path, keep_default_na=False, na_values=[''])
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(f'missing columns: {missing}')
    for c in DATES:
        df[c] = pd.to_datetime(df[c], format='%Y-%m-%d', errors='raise')
    return df


# ---------------------------------------------------------------- 2. CONTRACT AND KEY CHECKS
def validate_schema(df, expected_rows=EXPECTED_ROWS):
    """Raise SchemaError listing every violation of the data contract; return df unchanged if there are none."""
    errs = []
    if list(df.columns) != COLUMNS:
        errs.append(f'columns differ from the contract: extra={[c for c in df.columns if c not in COLUMNS]}, '
                    f'missing={[c for c in COLUMNS if c not in df.columns]}, order_ok={list(df.columns) == COLUMNS}')
    if expected_rows is not None and len(df) != expected_rows:
        errs.append(f'expected {expected_rows} rows, found {len(df)}')
    for c in NOT_NULL:
        if c in df and df[c].isna().any():
            errs.append(f'{c}: {int(df[c].isna().sum())} null values (not allowed)')
    for c in ('booking_id', 'customer_id', 'property_id', 'num_rooms', 'nights', 'property_star_rating', 'property_total_rooms'):
        if c in df and not pd.api.types.is_integer_dtype(df[c]):
            errs.append(f'{c}: expected integer dtype, found {df[c].dtype}')
    for c in ('adr', 'discount_amount', 'total_amount', 'review_rating'):
        if c in df and not pd.api.types.is_numeric_dtype(df[c]):
            errs.append(f'{c}: expected numeric dtype, found {df[c].dtype}')
    for c in DATES:
        if c in df and not pd.api.types.is_datetime64_any_dtype(df[c]):
            errs.append(f'{c}: expected datetime dtype, found {df[c].dtype} (use load_raw)')
    for c, ok in ALLOWED.items():
        if c in df:
            bad = sorted(set(df[c].dropna().astype(str)) - ok)
            if bad:
                errs.append(f'{c}: values outside the allowed set {sorted(ok)}: {bad}')
    for c, (lo, hi) in RANGES.items():
        if c in df and pd.api.types.is_numeric_dtype(df[c]):
            s = df[c].dropna()
            if lo is not None and (s < lo).any():
                errs.append(f'{c}: {int((s < lo).sum())} values below {lo}')
            if hi is not None and (s > hi).any():
                errs.append(f'{c}: {int((s > hi).sum())} values above {hi}')
    if {'review_rating', 'review_date'} <= set(df.columns) and (df.review_rating.isna() != df.review_date.isna()).any():
        errs.append('review_rating and review_date must be present together')
    if errs:
        raise SchemaError('data contract violated:\n  - ' + '\n  - '.join(errs))
    return df


def check_keys(df):
    """Premise of the normalised schema: ids are unique where they must be and determine their attributes."""
    assert df.booking_id.is_unique, 'booking_id is not unique'
    assert set(df.customer_loyalty_tier.unique()) == {'None', 'Silver', 'Gold', 'Platinum'}, 'DQ7 trap: tier parsing broke'
    assert df.customer_loyalty_tier.isna().sum() == 0
    for key, attrs in {'customer_id': ['customer_name', 'customer_segment', 'customer_signup_date', 'customer_home_city', 'customer_loyalty_tier'],
                       'property_id': ['property_name', 'property_city', 'property_star_rating', 'property_type', 'property_total_rooms']}.items():
        assert df.groupby(key)[attrs].nunique().max().max() == 1, f'{key} does not determine its attributes'
    assert df[['property_name', 'property_city']].drop_duplicates().shape[0] == df.property_id.nunique()   # UNIQUE(name, city) is safe


# ---------------------------------------------------------------- 3. FLAGS (nothing is dropped, only flagged)
def add_flags(df):
    """Return a copy with DQ1-DQ6 flags, derived columns and the two analysis populations (valid_core, valid_strict)."""
    df = df.copy()
    df['f_invalid_stay']    = df.checkout_date <= df.checkin_date                          # DQ1
    df['f_book_pre_signup'] = df.booking_date < df.customer_signup_date                    # DQ2
    df['f_zero_rooms']      = df.num_rooms == 0                                            # DQ3
    df['f_review_on_cxl']   = (df.booking_status == 'Cancelled') & df.review_rating.notna()  # DQ5
    df['rating_scale']      = np.where(df.customer_segment == 'Corporate', 10, 5)          # DQ6
    df['rating_norm_5']     = df.review_rating * 5 / df.rating_scale                       # DQ6: Corporate / 2
    df['lead_days']         = (df.checkin_date - df.booking_date).dt.days
    df['coupon_used']       = ~df.coupon_code.isin(['NONE']) & df.coupon_code.notna()      # blank and 'NONE' both mean no coupon
    df['f_review_pre_checkout'] = df.review_date < df.checkout_date                        # extra anomaly, informational only
    df['valid_core']   = ~(df.f_invalid_stay | df.f_zero_rooms)                            # DQ1 + DQ3
    df['valid_strict'] = df.valid_core & ~df.f_book_pre_signup                             # DQ1 + DQ2 + DQ3  (analysis set)
    return df


def integrity_checks(df):
    """Extra identities: total = adr * nights * rooms - discount, and nights = checkout - checkin. Returns two boolean Series (True = violated)."""
    calc = df.adr * df.nights * df.num_rooms - df.discount_amount
    return (df.total_amount - calc).abs() > 0.01, (df.checkout_date - df.checkin_date).dt.days != df.nights


# ---------------------------------------------------------------- 4. DATA QUALITY LOG
def build_log(df, price_bad, nights_bad):
    completed = df.booking_status == 'Completed'
    log = pd.DataFrame([
        ('DQ1 invalid stay (checkout <= checkin)', int(df.f_invalid_stay.sum()), 'Exclude from analysis (valid_core, valid_strict)'),
        ('   of which checkout == checkin', int((df.checkout_date == df.checkin_date).sum()), ''),
        ('   of which checkout < checkin',  int((df.checkout_date <  df.checkin_date).sum()), ''),
        ('DQ2 booking before signup', int(df.f_book_pre_signup.sum()), 'Excluded from valid_strict; kept in valid_core (sensitivity)'),
        ('DQ3 zero rooms', int(df.f_zero_rooms.sum()), 'Exclude (all carry total_amount = 0)'),
        ('Rows failing any of DQ1/DQ2/DQ3', int((~df.valid_strict).sum()), 'valid_strict = remaining rows'),
        ('Rows failing DQ1 or DQ3 only', int((~df.valid_core).sum()), 'valid_core = remaining rows'),
        ('DQ5 review on Cancelled booking', int(df.f_review_on_cxl.sum()), 'Rating ignored in rating stats; booking still counted as a cancellation'),
        ('DQ6 Corporate rows with a rating (1-10 scale)', int(((df.customer_segment == 'Corporate') & df.review_rating.notna()).sum()), 'Normalised to 5-point scale (rating / 2)'),
        ('DQ7 loyalty tier == None (kept as a real value)', int((df.customer_loyalty_tier == 'None').sum()), 'keep_default_na=False'),
        ('DQ8 non-Completed rows (Cancelled + No-Show)', int((~completed).sum()), 'Excluded from realized revenue'),
        ('Extra: total_amount != adr*nights*rooms - discount', int(price_bad.sum()), 'All are DQ3 rows; identity holds on every other row'),
        ('Extra: nights != checkout - checkin', int(nights_bad.sum()), 'Exactly the DQ1 rows'),
        ('Extra: review dated before checkout', int(df.f_review_pre_checkout.sum()), 'Informational; not excluded'),
        ('Extra: lead_days > 90 (all are DQ2 rows)', int((df.lead_days > 90).sum()), 'DQ2 exclusion also removes the lead-time outliers'),
    ], columns=['check', 'rows', 'treatment'])
    log['pct_of_12000'] = (log.rows / len(df) * 100).round(2)
    return log


# ---------------------------------------------------------------- 5. DATA-QUALITY QUESTIONS (printed findings)
def print_findings(df):
    completed = df.booking_status == 'Completed'
    print('\n=== A1: invalid stays ===')
    A1 = int(df.f_invalid_stay.sum())
    print('A1 =', A1)

    print('\n=== A2: review rating by segment ===')
    rev_all = df[df.review_rating.notna()]
    rev_ok  = rev_all[~rev_all.f_review_on_cxl]
    def seg_table(d, col):
        t = d.groupby('customer_segment')[col].agg(['count', 'min', 'max', 'mean']).round(3)
        return t
    print('(a) all reviews, as given:'); print(seg_table(rev_all, 'review_rating'))
    print('(b) excluding DQ5 (reviews on Cancelled):'); print(seg_table(rev_ok, 'review_rating'))
    print('(c) normalised to 5-point scale, excluding DQ5:'); print(seg_table(rev_ok, 'rating_norm_5'))
    print('Pooled mean, raw      :', round(rev_ok.review_rating.mean(), 3))
    print('Pooled mean, normalised:', round(rev_ok.rating_norm_5.mean(), 3))
    print('Corporate share of reviews:', round((rev_ok.customer_segment == 'Corporate').mean() * 100, 1), '%')

    print('\n=== A3: Luxury realized revenue ===')
    lux = df.property_type == 'Luxury'
    rules = {
     'R0 Luxury, all statuses (what NOT to do)': lux,
     'R1 Luxury + Completed only (DQ8)': lux & completed,
     'R2 R1 + exclude DQ1 invalid stays + DQ3 zero rooms': lux & completed & df.valid_core,
     'R3 R2 + exclude DQ2 booking-before-signup  <== HEADLINE': lux & completed & df.valid_strict,
    }
    rows = []
    for k, m in rules.items():
        rows.append((k, int(m.sum()), df.loc[m, 'total_amount'].sum()))
    res = pd.DataFrame(rows, columns=['rule', 'rows', 'revenue'])
    res['revenue_inr'] = res.revenue.map(inr)
    print(res[['rule', 'rows', 'revenue_inr']].to_string(index=False))
    head = df.loc[rules['R3 R2 + exclude DQ2 booking-before-signup  <== HEADLINE'], 'total_amount'].sum()
    r2 = df.loc[rules['R2 R1 + exclude DQ1 invalid stays + DQ3 zero rooms'], 'total_amount'].sum()
    print('\nA3 headline (R3) =', inr(head), f'| raw float {head:.2f}')
    print('Difference R2 - R3 (DQ2 effect):', inr(r2 - head))

    print('\n=== DQ8 check: platform-wide ===')
    tot_all = df.total_amount.sum(); tot_done = df.loc[completed, 'total_amount'].sum()
    print('All rows       :', inr(tot_all)); print('Completed rows :', inr(tot_done))
    print(f'Overstatement if all rows summed: {(tot_all / tot_done - 1) * 100:.1f}%  (overstatement from counting every status as revenue)')

    print('\n=== Cancellation sanity (feeds the cancellation analysis) ===')
    for name, m in [('raw all rows', pd.Series(True, index=df.index)), ('valid_core', df.valid_core), ('valid_strict', df.valid_strict)]:
        d = df[m]
        print(f'{name:13s} n={len(d):5d} cancel={((d.booking_status=="Cancelled").mean()*100):.2f}%  no-show={((d.booking_status=="No-Show").mean()*100):.2f}%')


def main(csv=None, out=OUT, expected_rows=EXPECTED_ROWS):
    csv = csv or (sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv'))
    os.makedirs(out, exist_ok=True)
    df = validate_schema(load_raw(csv), expected_rows)
    check_keys(df)
    df = add_flags(df)
    price_bad, nights_bad = integrity_checks(df)
    log = build_log(df, price_bad, nights_bad)
    log.to_csv(os.path.join(out, 'data_quality_log.csv'), index=False)
    df.to_csv(os.path.join(out, 'hotel_bookings_clean.csv'), index=False)
    pd.set_option('display.width', 250); pd.set_option('display.max_colwidth', 80)
    print('=== DATA QUALITY LOG ==='); print(log.to_string(index=False))
    print_findings(df)


if __name__ == '__main__':
    main()
