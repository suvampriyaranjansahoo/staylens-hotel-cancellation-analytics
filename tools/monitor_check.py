"""Prototype of the weekly cancellation monitor described in docs/MONITORING_AND_ROLLOUT.md.

A p-chart: for each check-in week, flag the cancellation rate if it falls outside  p_bar +/- 3*sqrt(p_bar*(1-p_bar)/n).
Baseline p_bar here is the whole extract (in-sample, so it demonstrates the mechanics only). In production the baseline
must come from a PRIOR period and be re-estimated on a schedule. Weeks with fewer than MIN_N bookings are marked 'thin'.

Run:  python tools/monitor_check.py        -> results/tables/q6_weekly_control_chart.csv
"""
import math
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_N = 30


def control_chart(d, baseline=None, z=3.0, min_n=MIN_N):
    """d needs columns checkin_date (datetime) and cancel (0/1). Returns one row per ISO week."""
    d = d.copy()
    d['week_start'] = (d['checkin_date'] - pd.to_timedelta(d['checkin_date'].dt.weekday, unit='D')).dt.normalize()
    g = d.groupby('week_start').agg(n=('cancel', 'size'), cancels=('cancel', 'sum')).reset_index()
    p = float(baseline) if baseline is not None else float(d['cancel'].mean())
    g['rate'] = g['cancels'] / g['n']
    se = (p * (1 - p) / g['n']).map(math.sqrt)
    g['baseline'] = p
    g['lcl'] = (p - z * se).clip(lower=0)
    g['ucl'] = (p + z * se).clip(upper=1)
    g['flag'] = 'within'
    g.loc[g['rate'] > g['ucl'], 'flag'] = 'above'
    g.loc[g['rate'] < g['lcl'], 'flag'] = 'below'
    g.loc[g['n'] < min_n, 'flag'] = 'thin'
    return g


def main():
    sys.path.insert(0, os.path.join(ROOT, 'src'))
    from staylens.dashboard import kpis
    d = kpis.load()
    cc = control_chart(d)
    out = os.path.join(ROOT, 'results', 'tables', 'q6_weekly_control_chart.csv')
    num = ['rate', 'baseline', 'lcl', 'ucl']
    cc.assign(**{c: cc[c].round(5) for c in num}).to_csv(out, index=False)
    print(f'{len(cc)} weeks; flagged above: {(cc.flag == "above").sum()}, below: {(cc.flag == "below").sum()}, thin: {(cc.flag == "thin").sum()}')
    print('wrote', out)


if __name__ == '__main__':
    main()
