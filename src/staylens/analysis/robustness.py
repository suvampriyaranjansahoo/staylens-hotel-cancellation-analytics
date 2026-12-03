"""
Step 5: does the recommended lever's evidence hold up? (stability, city mix and gap-over-time checks)

The recommendation rests on one comparison: OTA bookings made 40+ days ahead cancel at 26.8% against 18.6% for Direct
bookings at the same lead time. The 40-day cut-off was chosen after looking at the data, and the rollout plan uses Direct
40+ as the control group in a difference-in-differences design. Three questions follow, answered here:

  1. Stability.  Does the OTA minus Direct gap replicate in each half of 2024, without Goa June to August, and across cities?
  2. City mix.   Does it survive a logistic model with a city control (is it just a few cities)?
  3. Over time.  Is the gap stable across check-in months?  This is the closest thing to a parallel-trends check the data
                 allows: all of 2024 is pre-policy, so it tests whether the gap drifts, not whether a policy works.
                 The monthly table also records Direct's share of 40+ day bookings as the BASELINE for a spillover
                 check after rollout (guests moving from OTA to Direct would show up as a rise in that share).

Run (after data_quality.py):  python -m staylens.analysis.robustness [path/to/hotel_bookings_clean.csv]
Output: results/tables/q5_ota_gap_stability.csv, q5_ota_gap_monthly.csv, q5_ota_gap_summary.csv
Every verdict is a rule applied to the numbers (see `stability`), not a manual call.
"""
import os, sys
import numpy as np
import pandas as pd
from scipy.stats import chi2, fisher_exact

from staylens.paths import ROOT
from staylens.weather import impact as wi                      # reuse the tested Newcombe CI and IRLS logit; no second copy

LONG_LEAD = 40                                   # days; the cut-off used in the report
MIN_N = 30                                       # a stratum with fewer bookings in either arm is flagged thin
KEY_STRATA = ['All', 'Check-in Jan-Jun', 'Check-in Jul-Dec', 'Excluding Goa Jun-Aug']
ARMS = ['OTA', 'Direct Website']


def prepare(df):
    """Analysis set (valid_strict) with the columns this script needs."""
    a = df[df.valid_strict].copy().reset_index(drop=True)
    a['cancel'] = (a.booking_status == 'Cancelled').astype(int)
    a['month'] = pd.to_datetime(a.checkin_date).dt.month
    a['long'] = a.lead_days >= LONG_LEAD
    return a


def gap_row(d, label):
    """OTA minus Direct cancellation rate (pp) with a Newcombe 95% CI and Fisher p, for rows already filtered to long leads."""
    o, r = d[d.booking_channel == 'OTA'], d[d.booking_channel == 'Direct Website']
    row = dict(stratum=label, n_ota=len(o), k_ota=int(o.cancel.sum()), n_direct=len(r), k_direct=int(r.cancel.sum()))
    if len(o) == 0 or len(r) == 0:
        row.update(rate_ota=np.nan, rate_direct=np.nan, gap_pp=np.nan, gap_lo_pp=np.nan, gap_hi_pp=np.nan, fisher_p=np.nan, thin=True)
        return row
    rd, lo, hi = wi.newcombe_rd(row['k_ota'], row['n_ota'], row['k_direct'], row['n_direct'])
    p = fisher_exact([[row['k_ota'], row['n_ota'] - row['k_ota']], [row['k_direct'], row['n_direct'] - row['k_direct']]])[1]
    row.update(rate_ota=row['k_ota'] / row['n_ota'], rate_direct=row['k_direct'] / row['n_direct'], gap_pp=rd * 100,
               gap_lo_pp=lo * 100, gap_hi_pp=hi * 100, fisher_p=p, thin=bool(min(len(o), len(r)) < MIN_N))
    return row


def long_two_arm(a):
    return a[a.long & a.booking_channel.isin(ARMS)]


def city_adjusted_or(base):
    """Odds ratio for OTA vs Direct among long-lead bookings, controlling for city (own IRLS logit)."""
    X = pd.get_dummies(base.property_city.astype(str), drop_first=True, dtype=float)
    X['ota'] = (base.booking_channel == 'OTA').astype(float)
    b, se, _ = wi.logit_fit(X.values, base.cancel.values); k = X.columns.get_loc('ota') + 1
    return float(np.exp(b[k])), float(np.exp(b[k] - 1.96 * se[k])), float(np.exp(b[k] + 1.96 * se[k]))


def stability(a):
    """Table of the OTA-Direct gap by stratum, and a summary whose `holds` flag follows a fixed rule:
    holds = gap > 0 in all four key strata AND the overall CI excludes 0 AND the city-adjusted odds ratio CI excludes 1."""
    base = long_two_arm(a)
    rows = [gap_row(base, 'All'),
            gap_row(base[base.month <= 6], 'Check-in Jan-Jun'),
            gap_row(base[base.month >= 7], 'Check-in Jul-Dec'),
            gap_row(base[~((base.property_city == 'Goa') & base.month.isin([6, 7, 8]))], 'Excluding Goa Jun-Aug')]
    rows += [gap_row(base[base.property_city == c], f'City: {c}') for c in sorted(base.property_city.unique())]
    tab = pd.DataFrame(rows)
    key = tab[tab.stratum.isin(KEY_STRATA)].set_index('stratum')
    failed = [s for s in KEY_STRATA if not key.loc[s, 'gap_pp'] > 0]
    overall = key.loc['All']
    if not overall.gap_lo_pp > 0: failed.append('All (CI includes 0)')
    or_, or_lo, or_hi = city_adjusted_or(base)
    if not or_lo > 1: failed.append('City-adjusted odds ratio (CI includes 1)')
    cities = tab[tab.stratum.str.startswith('City:') & ~tab.thin]
    summ = dict(holds=len(failed) == 0, failed=failed, or_city_adjusted=or_, or_lo=or_lo, or_hi=or_hi,
                cities_tested=int(len(cities)), cities_positive=int((cities.gap_pp > 0).sum()))
    return tab, summ


def monthly_gap(a):
    """Per check-in month: OTA and Direct long-lead rates, the gap, and Direct's share of ALL long-lead bookings (spillover baseline)."""
    long_all = a[a.long]; base = long_two_arm(a); rows = []
    for m in range(1, 13):
        g = gap_row(base[base.month == m], f'month {m}')
        rows.append(dict(month=m, n_ota=g['n_ota'], rate_ota=g['rate_ota'], n_direct=g['n_direct'], rate_direct=g['rate_direct'], gap_pp=g['gap_pp'],
                         direct_share_of_long=(long_all[(long_all.month == m)].booking_channel == 'Direct Website').mean() if (long_all.month == m).any() else np.nan))
    return pd.DataFrame(rows)


def month_interaction_p(a):
    """Likelihood-ratio p for a linear OTA x month interaction (does the gap drift across the year?). Low power with one year."""
    base = long_two_arm(a)
    X = pd.get_dummies(base.property_city.astype(str), drop_first=True, dtype=float)
    X['ota'] = (base.booking_channel == 'OTA').astype(float); X['month_c'] = (base.month - 6.5) / 5.5
    _, _, ll0 = wi.logit_fit(X.values, base.cancel.values)
    X['ota_x_month'] = X.ota * X.month_c
    _, _, ll1 = wi.logit_fit(X.values, base.cancel.values)
    return float(chi2.sf(max(0.0, 2 * (ll1 - ll0)), 1))


def main():
    csv = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'results', 'data', 'hotel_bookings_clean.csv')
    tab_dir = os.path.join(ROOT, 'results', 'tables'); os.makedirs(tab_dir, exist_ok=True)
    df = pd.read_csv(csv, keep_default_na=False, na_values=[''], parse_dates=['checkin_date'])
    assert set(df.customer_loyalty_tier.unique()) == {'None', 'Silver', 'Gold', 'Platinum'}   # DQ7 guard
    a = prepare(df)
    tab, summ = stability(a); mon = monthly_gap(a); p_int = month_interaction_p(a)
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
    show = tab.copy(); show[['rate_ota', 'rate_direct']] = (show[['rate_ota', 'rate_direct']] * 100).round(1)
    print('OTA minus Direct cancellation gap at 40+ day lead (percentage points):'); print(show.round(3).to_string(index=False))
    print('\nBy check-in month:'); print(mon.round(3).to_string(index=False))
    verdict = ('The OTA-Direct gap replicates in every key stratum and survives a city control.' if summ['holds']
               else 'The gap does NOT hold everywhere: ' + '; '.join(summ['failed']) + '.')
    drift = ('no evidence that the gap drifts across months (but one year of data has little power for this)' if p_int >= 0.05
             else 'the gap changes across months; the difference-in-differences design must allow for that')
    print(f"\nCity-adjusted odds ratio {summ['or_city_adjusted']:.2f} (95% CI {summ['or_lo']:.2f} to {summ['or_hi']:.2f}); "
          f"{summ['cities_positive']} of {summ['cities_tested']} cities with enough bookings show a positive gap.")
    print(f'OTA x month interaction p = {p_int:.3f}: {drift}.\nVERDICT: {verdict}')
    tab.round(5).to_csv(os.path.join(tab_dir, 'q5_ota_gap_stability.csv'), index=False)
    mon.round(5).to_csv(os.path.join(tab_dir, 'q5_ota_gap_monthly.csv'), index=False)
    pd.DataFrame([('holds', summ['holds']), ('failed', '; '.join(summ['failed'])), ('or_city_adjusted', round(summ['or_city_adjusted'], 4)),
                  ('or_lo', round(summ['or_lo'], 4)), ('or_hi', round(summ['or_hi'], 4)), ('cities_tested', summ['cities_tested']),
                  ('cities_positive', summ['cities_positive']), ('month_interaction_p', round(p_int, 4)), ('verdict', verdict), ('drift_reading', drift)],
                 columns=['metric', 'value']).to_csv(os.path.join(tab_dir, 'q5_ota_gap_summary.csv'), index=False)
    print('\nSaved q5_ota_gap_*.csv to', tab_dir)


if __name__ == '__main__':
    main()
