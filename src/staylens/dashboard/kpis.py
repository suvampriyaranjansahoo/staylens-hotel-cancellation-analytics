"""Pure-pandas KPI helpers for the optional dashboard (no Streamlit import, so they are unit-tested).

All rates use the strict analysis population (valid_strict) and are DESCRIPTIVE associations, not causal effects.
"""
import math
import os
import pandas as pd

from staylens.paths import ROOT
CLEAN = os.path.join(ROOT, 'results', 'data', 'hotel_bookings_clean.csv')
LEAD_EDGES = [-1, 7, 14, 30, 40, 90, 10000]
LEAD_LABELS = ['0-7', '8-14', '15-30', '31-40', '41-90', '90+']
MIN_N = 30        # below this a rate is shown but flagged as thin


def wilson(k, n, z=1.96):
    if n == 0:
        return (float('nan'), float('nan'))
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def prepare(df):
    """Keep the strict analysis population and add cancel / month / lead_band."""
    d = df[df['valid_strict'].astype(bool)].copy()
    d['checkin_date'] = pd.to_datetime(d['checkin_date'])
    d['month'] = d['checkin_date'].dt.month
    d['cancel'] = d['booking_status'].eq('Cancelled').astype(int)
    d['lead_band'] = pd.cut(d['lead_days'], LEAD_EDGES, labels=LEAD_LABELS).astype(str)
    return d


def load(path=CLEAN):
    return prepare(pd.read_csv(path, keep_default_na=False, na_values=['']))


def apply_filters(d, cities=None, channels=None, bands=None, months=None):
    m = pd.Series(True, index=d.index)
    if cities: m &= d['property_city'].isin(cities)
    if channels: m &= d['booking_channel'].isin(channels)
    if bands: m &= d['lead_band'].isin(bands)
    if months: m &= d['month'].isin(months)
    return d[m]


def headline(d):
    n, k = len(d), int(d['cancel'].sum())
    lo, hi = wilson(k, n)
    return dict(n=n, cancels=k, rate=k / n if n else float('nan'), lo=lo, hi=hi)


def rate_table(d, by):
    g = d.groupby(by, observed=True).agg(n=('cancel', 'size'), cancels=('cancel', 'sum')).reset_index()
    g['rate'] = g['cancels'] / g['n']
    ci = g.apply(lambda r: wilson(int(r.cancels), int(r.n)), axis=1)
    g['lo'] = [c[0] for c in ci]
    g['hi'] = [c[1] for c in ci]
    g['thin'] = g['n'] < MIN_N
    return g
