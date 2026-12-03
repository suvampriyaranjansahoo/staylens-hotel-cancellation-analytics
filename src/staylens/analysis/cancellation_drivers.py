"""
Step 2: cancellation drivers: landscape, rate vs. volume, root-cause tests (Q1-Q3).
Run:  python -m staylens.analysis.cancellation_drivers [path/to/hotel_bookings_clean.csv]
Input : results/data/hotel_bookings_clean.csv  (made by data_quality.py)
Output: results/tables/*.csv, results/figures/*.png, and a printed log of every number used in the write-up.

Definitions used consistently across the project:
  analysis set     = valid_strict rows (no DQ1 / DQ2 / DQ3)               -> 11,661 bookings on the delivered file
  cancellation rate = Cancelled / all analysis-set bookings (No-Show reported separately)
  season / month    = CHECK-IN month
  slice             = city x check-in month, minimum n = 30 for any ranking by rate
"""
import os, sys
import numpy as np
import pandas as pd
from scipy.stats import chi2, chi2_contingency, fisher_exact, ks_2samp
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from staylens.analysis.stats_core import wilson, logit_fit

from staylens.paths import ROOT
CSV = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'results', 'data', 'hotel_bookings_clean.csv')
TAB = os.path.join(ROOT, 'results', 'tables'); FIG = os.path.join(ROOT, 'results', 'figures')
os.makedirs(TAB, exist_ok=True); os.makedirs(FIG, exist_ok=True)
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40); pd.set_option('display.max_rows', 200)
rng = np.random.default_rng(42)
BENCH = 0.12            # industry benchmark cancellation rate
MIN_N = 30              # minimum slice size for rate ranking

# ------------------------------------------------------------------ load analysis set
df = pd.read_csv(CSV, keep_default_na=False, na_values=[''],
                 parse_dates=['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date'])
a = df[df.valid_strict].copy().reset_index(drop=True)
a['cancel'] = (a.booking_status == 'Cancelled').astype(int)
a['noshow'] = (a.booking_status == 'No-Show').astype(int)
a['month'] = a.checkin_date.dt.month
a['lead_group'] = pd.cut(a.lead_days, [0, 7, 25, 90], labels=['Short (2-7d)', 'Medium (15-25d)', 'Long (40-90d)'])
a['stars'] = a.property_star_rating.astype(str)
a['lead'] = a.lead_days.astype(str)            # lead_days only takes 7 values: 2,7,15,25,40,60,90
a['coupon'] = np.where(a.coupon_used, 'coupon', 'no coupon')
N, C = len(a), int(a.cancel.sum()); BASE = C / N
print(f'Analysis set N={N:,}  cancellations={C:,}  rate={BASE:.4%}  no-show rate={a.noshow.mean():.4%}')
print('lead_days values:', sorted(a.lead_days.unique()), '(discrete - there is no 8-14 day booking)')

# wilson() and logit_fit() (IRLS logistic regression, no statsmodels) live in stats_core.py so tests can cross-check them.
def design(frame, cols):
    return pd.get_dummies(frame[cols].astype(str), drop_first=True, dtype=float)

# =================================================================== Q1  LANDSCAPE
print('\n' + '=' * 30 + ' Q1 LANDSCAPE ' + '=' * 30)
dims = ['customer_loyalty_tier', 'booking_channel', 'lead', 'property_city', 'month', 'customer_home_city', 'stars',
        'property_type', 'payment_method', 'room_type', 'customer_segment', 'coupon']
ll_null = N * (BASE * np.log(BASE) + (1 - BASE) * np.log(1 - BASE))
rows = []
for d in dims:
    t = pd.crosstab(a[d], a.cancel); chi_, p_, dof, _ = chi2_contingency(t, correction=False)
    v = np.sqrt(chi_ / (N * (min(t.shape) - 1)))
    g = a.groupby(d).cancel.agg(['size', 'mean']); g = g[g['size'] >= MIN_N]
    _, _, ll_d = logit_fit(design(a, [d]).values, a.cancel.values)
    lr = 2 * (ll_d - ll_null)
    rows.append((d, a[d].nunique(), g['mean'].min(), g['mean'].max(), g['mean'].max() - g['mean'].min(), v, p_, lr, dof, lr / dof))
q1 = pd.DataFrame(rows, columns=['dimension', 'levels', 'min_rate', 'max_rate', 'spread_pp', 'cramers_v', 'chi2_p', 'LR_chi2', 'df', 'LR_per_df'])
q1['spread_pp'] *= 100
q1 = q1.sort_values('cramers_v', ascending=False)
q1.round(4).to_csv(os.path.join(TAB, 'q1_dimension_ranking.csv'), index=False)
print(q1.round(4).to_string(index=False))

# post-hoc single-slice indicator (found AFTER looking at the heatmap, so treated with a permutation test further below)
a['goa_monsoon'] = ((a.property_city == 'Goa') & a.month.isin([6, 7, 8])).astype(int)
_, _, ll_g = logit_fit(a[['goa_monsoon']].values, a.cancel.values)
lr_g = 2 * (ll_g - ll_null)
print(f"\nPost-hoc: single indicator 'Goa x Jun-Aug' (1 df): LR chi2 = {lr_g:.1f}  -> {lr_g:.1f} per df "
      f"(vs best full dimension: {q1.LR_per_df.max():.1f} per df)")

# city x month matrix
n_cm = a.pivot_table(index='property_city', columns='month', values='cancel', aggfunc='size')
k_cm = a.pivot_table(index='property_city', columns='month', values='cancel', aggfunc='sum')
rate_cm = k_cm / n_cm
(rate_cm * 100).round(1).to_csv(os.path.join(TAB, 'q1_city_month_rate_pct.csv'))
n_cm.to_csv(os.path.join(TAB, 'q1_city_month_n.csv'))
# channel x lead group
ch_lead = a.groupby(['lead_group', 'booking_channel'], observed=True).cancel.agg(['size', 'sum', 'mean']).reset_index()
ch_lead.round(4).to_csv(os.path.join(TAB, 'q1_channel_by_lead.csv'), index=False)
print('\nChannel x lead group:'); print(ch_lead.round(3).to_string(index=False))
print('\nLead group:'); print(a.groupby('lead_group', observed=True).cancel.agg(['size', 'mean']).round(4))

# ---- Figure 1
months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
order = list((a.groupby('property_city').cancel.mean()).sort_values(ascending=False).index)
R = rate_cm.loc[order] * 100; Nn = n_cm.loc[order]
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 11.5), gridspec_kw={'height_ratios': [1.55, 1]})
norm = TwoSlopeNorm(vmin=0, vcenter=BASE * 100, vmax=50)
masked = R.where(Nn >= MIN_N)
im = ax1.imshow(masked.values, cmap='RdYlBu_r', norm=norm, aspect='auto')
for i in range(R.shape[0]):
    for j in range(R.shape[1]):
        n_ = Nn.values[i, j]
        if n_ < MIN_N:
            ax1.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, facecolor='#d9d9d9', edgecolor='white'))
            ax1.text(j, i, f'n={n_}', ha='center', va='center', fontsize=8, color='#666')
        else:
            v = R.values[i, j]
            ax1.text(j, i - 0.08, f'{v:.0f}%', ha='center', va='center', fontsize=11.5, fontweight='bold',
                     color='white' if (v > 33 or v < 11) else '#222')
            ax1.text(j, i + 0.30, f'n={n_}', ha='center', va='center', fontsize=7.5, color='white' if (v > 33 or v < 11) else '#444')
ax1.set_xticks(range(12)); ax1.set_xticklabels(months); ax1.set_yticks(range(len(order))); ax1.set_yticklabels(order)
ax1.set_xlabel('Check-in month (2024)'); ax1.set_ylabel('Property city (sorted by overall rate)')
ax1.set_title(f'A. Cancellation rate by city x check-in month\n(grey = fewer than {MIN_N} bookings; centre colour = platform rate {BASE * 100:.1f}%)', fontsize=10.5)
ax1.add_patch(plt.Rectangle((4.5, order.index('Goa') - .5), 3, 1, fill=False, edgecolor='black', lw=2.4))
cb = fig.colorbar(im, ax=ax1, fraction=0.03, pad=0.015); cb.set_label('Cancellation rate (%)')
# panel B
cols = {'Direct Website': '#4c9f70', 'Travel Agent': '#6baed6', 'Corporate Portal': '#fd8d3c', 'OTA': '#cb181d'}
groups = ['Short (2-7d)', 'Medium (15-25d)', 'Long (40-90d)']; w = 0.2
for i, ch in enumerate(cols):
    sub = ch_lead[ch_lead.booking_channel == ch].set_index('lead_group').loc[groups]
    xs = np.arange(3) + (i - 1.5) * w
    ax2.bar(xs, sub['mean'] * 100, w, label=ch, color=cols[ch])
    for x_, v_, n_ in zip(xs, sub['mean'] * 100, sub['size']):
        ax2.text(x_, v_ + .4, f'{v_:.0f}', ha='center', fontsize=7.5, zorder=5, bbox=dict(facecolor='white', edgecolor='none', pad=0.6, alpha=0.85))
ax2.axhline(BASE * 100, color='k', ls='--', lw=1, label=f'platform {BASE * 100:.1f}%')
ax2.axhline(BENCH * 100, color='grey', ls=':', lw=1.2, label=f'benchmark {BENCH * 100:.0f}%')
ax2.set_xticks(range(3)); ax2.set_xticklabels(groups); ax2.set_ylabel('Cancellation rate (%)'); ax2.set_xlabel('Booking lead time')
ax2.set_ylim(0, 32); ax2.legend(title='Channel and reference lines', fontsize=8, loc='upper left', ncol=3)
ax2.set_title('B. Cancellation rate by channel x lead time\n(each bar n = 400 to 1,800)', fontsize=10.5)
fig.suptitle('Figure 1. Cancellation landscape: the hotspot is Goa in June-August;\nchannel, lead time and loyalty tier shift the rate only moderately',
             fontsize=11, fontweight='bold', y=1.0)
fig.tight_layout(); fig.savefig(os.path.join(FIG, 'fig01_landscape.png'), dpi=190, bbox_inches='tight'); plt.close(fig)

# =================================================================== Q2  RATE vs VOLUME
print('\n' + '=' * 30 + ' Q2 RATE vs VOLUME ' + '=' * 30)
sl = a.groupby(['property_city', 'month']).cancel.agg(n='size', cancels='sum').reset_index()
sl['rate'] = sl.cancels / sl.n
sl['share_of_all_cancels_pct'] = sl.cancels / C * 100
sl['excess_vs_12pct'] = sl.cancels - BENCH * sl.n
sl['pp_if_fixed_to_12pct'] = sl.excess_vs_12pct / N * 100
sl['pp_if_all_cancels_removed'] = sl.cancels / N * 100
sl['slice'] = sl.property_city + ' ' + sl.month.map(lambda m: months[m - 1])
elig = sl[sl.n >= MIN_N]
top_rate = elig.sort_values(['rate', 'cancels'], ascending=False).head(3)
top_cnt_all = sl.sort_values(['cancels', 'rate'], ascending=False)
cut = top_cnt_all.cancels.iloc[2]
top_cnt = top_cnt_all[top_cnt_all.cancels >= cut]       # keeps ties at the third place
cols_out = ['slice', 'n', 'cancels', 'rate', 'share_of_all_cancels_pct', 'excess_vs_12pct', 'pp_if_fixed_to_12pct', 'pp_if_all_cancels_removed']
top_rate[cols_out].round(4).to_csv(os.path.join(TAB, 'q2_top3_by_rate.csv'), index=False)
top_cnt[cols_out].round(4).to_csv(os.path.join(TAB, 'q2_top3_by_count.csv'), index=False)
sl.sort_values('rate', ascending=False).round(4).to_csv(os.path.join(TAB, 'q2_all_city_month_slices.csv'), index=False)
print(f'{len(elig)} of {len(sl)} city-month slices have n >= {MIN_N} (Jaipur: only Jun reaches 30; every other Jaipur month is below it)')
print('\nTABLE A  top 3 by RATE (n>=30):'); print(top_rate[cols_out].round(3).to_string(index=False))
print(f'\nTABLE B  top by COUNT (ties at {cut} cancellations kept):'); print(top_cnt[cols_out].round(3).to_string(index=False))
print('Overlap between the two lists:', sorted(set(top_rate.slice) & set(top_cnt.slice)))
cy = a.groupby('property_city').cancel.agg(n='size', cancels='sum'); cy['rate'] = cy.cancels / cy.n
print('\nCity level  top rate:', cy.sort_values('rate', ascending=False).head(3).round(3).to_dict('index'))
print('City level  top count:', cy.sort_values('cancels', ascending=False).head(3).round(3).to_dict('index'))
need = 0.05 * N
print(f'\n5pp target math: N={N:,}; 5pp = {need:.0f} fewer cancellations (from {C:,} to {C - need:.0f}); '
      f'total gap to the 12% benchmark = {(C - BENCH * N):.0f} cancellations = {(C - BENCH * N) / N * 100:.2f}pp')
print(f"Largest single slice by rate, Goa Jun (n=54): even removing ALL its cancellations = {27 / N * 100:.2f}pp")

fig, ax = plt.subplots(figsize=(9, 6))
ax.scatter(sl.cancels, sl.rate * 100, s=sl.n * 1.1, alpha=.5, color='#6baed6', edgecolor='white')
hl = sl[sl.property_city == 'Goa']
ax.scatter(hl.cancels, hl.rate * 100, s=hl.n * 1.1, alpha=.85, color='#cb181d', edgecolor='white', label='Goa slices')
lab = sl[(sl.rate >= .3) & (sl.n >= MIN_N) | (sl.cancels >= 37)].sort_values('rate', ascending=False)
ax.axhline(BASE * 100, color='k', ls='--', lw=1); ax.text(1, BASE * 100 + .8, f'platform {BASE * 100:.1f}%', fontsize=8)
ax.axhline(BENCH * 100, color='grey', ls=':', lw=1); ax.text(1, BENCH * 100 + .8, f'benchmark {BENCH * 100:.0f}%', fontsize=8, color='grey')
ax.set_xlabel('Cancellations in the slice (volume)'); ax.set_ylabel('Cancellation rate (%) (rate)')
ax.set_title('Figure 3. Rate vs volume for 120 city x month slices (bubble = bookings)\nHigh-rate slices are small; high-volume slices sit near the platform average', fontsize=10.5, fontweight='bold')
ax.legend(loc='upper left'); fig.tight_layout()
# Label placement that avoids collisions: try several offsets per label and keep the first one that stays inside the plot,
# does not overlap another label / text, and does not sit on another labelled point.
from matplotlib.transforms import Bbox
from matplotlib.text import Text
ax.set_xlim(-1.5, 41)          # a little room on the right so labels never leave the plot
fig.canvas.draw(); rend = fig.canvas.get_renderer(); axbox = ax.get_window_extent(rend)
placed = [t.get_window_extent(rend) for t in ax.texts] + [ax.get_legend().get_window_extent(rend)]
pts = {r['slice']: ax.transData.transform((r.cancels, r.rate * 100)) for _, r in lab.iterrows()}
# Slices that sit on (almost) the same spot share ONE label ('Goa Mar / Kochi Aug'), so no label is ambiguous.
groups = []                                              # each: [anchor_x_data, anchor_y_data, [names], anchor_px]
for _, r in lab.iterrows():
    px = ax.transData.transform((r.cancels, r.rate * 100))
    for g in groups:
        if abs(g[3][0] - px[0]) < 9 and abs(g[3][1] - px[1]) < 9: g[2].append(r['slice']); break
    else: groups.append([r.cancels, r.rate * 100, [r['slice']], px])
dots = {g[2][0]: Bbox([[g[3][0] - 6, g[3][1] - 6], [g[3][0] + 6, g[3][1] + 6]]) for g in groups}
OFFSETS = [(5, 4, 'left', 'bottom'), (5, -4, 'left', 'top'), (-5, 4, 'right', 'bottom'), (-5, -4, 'right', 'top'), (0, 8, 'center', 'bottom'),
           (0, -8, 'center', 'top'), (7, 12, 'left', 'bottom'), (7, -12, 'left', 'top'), (-7, 12, 'right', 'bottom'), (-7, -12, 'right', 'top'),
           (-12, 0, 'right', 'center'), (12, 0, 'left', 'center'), (-16, 18, 'right', 'bottom'), (-16, -18, 'right', 'top'),
           (16, 18, 'left', 'bottom'), (16, -18, 'left', 'top'), (-26, 8, 'right', 'center'), (-26, -8, 'right', 'center'),
           (-34, 24, 'right', 'bottom'), (-34, -24, 'right', 'top'), (-22, 30, 'right', 'bottom'), (-22, -30, 'right', 'top')]
for gx, gy, names, _px in groups:
    name = ' / '.join(names); chosen = None
    for dx, dy, ha, va in OFFSETS:
        t = ax.annotate(name, (gx, gy), fontsize=7.5, xytext=(dx, dy), textcoords='offset points', ha=ha, va=va,
                        arrowprops=dict(arrowstyle='-', color='#555555', lw=0.6, shrinkA=1, shrinkB=3))
        t.update_positions(rend); bb = Text.get_window_extent(t, rend)       # text box only (the leader line is not part of the label)
        inside = bb.x0 >= axbox.x0 + 2 and bb.x1 <= axbox.x1 - 2 and bb.y0 >= axbox.y0 + 2 and bb.y1 <= axbox.y1 - 2
        if inside and not any(bb.overlaps(o) for o in placed) and not any(bb.overlaps(d) for k, d in dots.items() if k != names[0]):
            chosen = bb; break
        t.remove()
    if chosen is None:      # nothing fits: fall back to the default offset rather than drop the label
        t = ax.annotate(name, (gx, gy), fontsize=7.5, xytext=(5, 4), textcoords='offset points',
                        arrowprops=dict(arrowstyle='-', color='#555555', lw=0.6, shrinkA=1, shrinkB=3)); t.update_positions(rend); chosen = Text.get_window_extent(t, rend)
    placed.append(chosen)
fig.savefig(os.path.join(FIG, 'fig03_rate-vs-volume.png'), dpi=190); plt.close(fig)

# =================================================================== Q3  ROOT CAUSE
print('\n' + '=' * 30 + ' Q3 ROOT CAUSE ' + '=' * 30)
print('Worst-rate slice: top 3 by rate are Goa Jun, Goa Aug, Goa Jul (consecutive monsoon months) -> slice S = Goa, check-in Jun-Aug')
S = a.goa_monsoon == 1; G = a.property_city == 'Goa'; M = a.month.isin([6, 7, 8])
def rr(m): return int(a.cancel[m].sum()), int(m.sum())
kS, nS = rr(S); obs = kS / nS; rest = a.cancel[~S].mean()
lo, hi = wilson(kS, nS)
print(f'S = Goa Jun-Aug: {kS}/{nS} = {obs:.2%} (95% Wilson CI {lo:.1%} to {hi:.1%}); rest of platform {rest:.2%}; gap = {(obs - rest) * 100:.1f}pp')
kj, nj = rr(G & (a.month == 6)); print(f'Robustness: Goa June alone {kj}/{nj} = {kj / nj:.1%}')

rows3 = []
# H1 lead time
rest_lead = a[~S].lead_days; sl_lead = a[S].lead_days
ks = ks_2samp(sl_lead, rest_lead)
print(f'\nH1 LEAD TIME  mean {sl_lead.mean():.1f}d vs {rest_lead.mean():.1f}d | median {sl_lead.median():.0f} vs {rest_lead.median():.0f} | KS stat={ks.statistic:.3f}, p={ks.pvalue:.2f}')
print('   share of bookings with lead >= 40d: slice', f'{(sl_lead >= 40).mean():.1%}', 'vs rest', f'{(rest_lead >= 40).mean():.1%}')
def expected(col):
    rr_ = a[~S].groupby(col, observed=True).cancel.mean(); mix = a[S][col].value_counts(normalize=True)
    return float((mix * rr_.reindex(mix.index)).sum())
a['combo'] = a.lead + '|' + a.booking_channel + '|' + a.customer_loyalty_tier
for label, col in [('H1 lead time mix', 'lead'), ('H2 channel mix', 'booking_channel'), ('Extra: loyalty-tier mix', 'customer_loyalty_tier'),
                   ('Extra: segment mix', 'customer_segment'), ('Combined lead x channel x tier mix', 'combo')]:
    e = expected(col); share = (e - rest) / (obs - rest)
    rows3.append((label, rest * 100, e * 100, obs * 100, share * 100))
    print(f'   {label:36s} expected rate if S had the platform rate for its mix = {e:.2%} | explained share of gap = {share:.1%}')
ch_mix = pd.DataFrame({'slice': a[S].booking_channel.value_counts(normalize=True), 'rest': a[~S].booking_channel.value_counts(normalize=True)}).round(3)
print('\nH2 channel mix (share of bookings):'); print(ch_mix.T)
print('H2 rate by channel inside S vs Goa other months vs rest:')
strat = pd.DataFrame({'S_n': a[S].groupby('booking_channel').size(), 'S_rate': a[S].groupby('booking_channel').cancel.mean(),
                      'Goa_other_rate': a[G & ~M].groupby('booking_channel').cancel.mean(), 'rest_rate': a[~S].groupby('booking_channel').cancel.mean()}).round(3)
print(strat)
strat_l = pd.DataFrame({'S_n': a[S].groupby('lead_group', observed=True).size(), 'S_rate': a[S].groupby('lead_group', observed=True).cancel.mean(),
                        'Goa_other_rate': a[G & ~M].groupby('lead_group', observed=True).cancel.mean(), 'rest_rate': a[~S].groupby('lead_group', observed=True).cancel.mean()}).round(3)
print('H1 rate by lead group inside S:'); print(strat_l)
strat.to_csv(os.path.join(TAB, 'q3_slice_by_channel.csv')); strat_l.to_csv(os.path.join(TAB, 'q3_slice_by_lead.csv'))
print(f"-> S is above Goa-other-months in {int((strat.S_rate > strat.Goa_other_rate).sum())}/4 channels and {int((strat_l.S_rate > strat_l.Goa_other_rate).sum())}/3 lead groups")

# H3 four-cell design
cells = {'Goa, Jun-Aug (slice S)': S, 'Goa, other 9 months': G & ~M, 'Other 9 cities, Jun-Aug': ~G & M, 'Other 9 cities, other 9 months': ~G & ~M}
fc = []
for nm, m in cells.items():
    k, n = rr(m); l_, h_ = wilson(k, n); fc.append((nm, n, k, k / n, l_, h_))
fc = pd.DataFrame(fc, columns=['cell', 'n', 'cancels', 'rate', 'ci_low', 'ci_high']); fc.round(4).to_csv(os.path.join(TAB, 'q3_four_cell.csv'), index=False)
print('\nH3 FOUR-CELL TABLE'); print(fc.round(4).to_string(index=False))
p = fc.rate.values; nn = fc.n.values
did = (p[0] - p[1]) - (p[2] - p[3])
boot = []
for _ in range(10000):
    d = rng.binomial(nn, p) / nn; boot.append((d[0] - d[1]) - (d[2] - d[3]))
bl, bh = np.percentile(boot, [2.5, 97.5])
print(f'Same city, other months : S minus Goa-other = {(p[0] - p[1]) * 100:+.1f}pp')
print(f'Other cities, same months: S minus others-Jun-Aug = {(p[0] - p[2]) * 100:+.1f}pp ; (Jun-Aug effect elsewhere = {(p[2] - p[3]) * 100:+.1f}pp)')
print(f'Difference-in-differences = {did * 100:.1f}pp (bootstrap 95% CI {bl * 100:.1f} to {bh * 100:.1f})')
for nm, (i, j) in {'S vs Goa other months': (0, 1), 'S vs other cities Jun-Aug': (0, 2)}.items():
    t = [[fc.cancels[i], fc.n[i] - fc.cancels[i]], [fc.cancels[j], fc.n[j] - fc.cancels[j]]]
    orr, pv = fisher_exact(t); print(f'   Fisher exact {nm}: odds ratio {orr:.2f}, p = {pv:.1e}')
# month profile
prof = pd.DataFrame({'Goa_rate': (k_cm.loc['Goa'] / n_cm.loc['Goa']) * 100,
                     'Goa_n': n_cm.loc['Goa'],
                     'Others_rate': (k_cm.drop('Goa').sum() / n_cm.drop('Goa').sum()) * 100}).round(1)
print('\nMonthly profile, Goa vs the other 9 cities:'); print(prof.T.to_string())
prof.to_csv(os.path.join(TAB, 'q3_month_profile_goa_vs_others.csv'))

# Controls: logistic regression with main effects, then add the Goa-monsoon indicator
base_cols = ['property_city', 'month', 'booking_channel', 'lead', 'customer_loyalty_tier']
X0 = design(a, base_cols); y = a.cancel.values
b0, se0, ll0 = logit_fit(X0.values, y)
X1 = X0.copy(); X1['goa_monsoon'] = a.goa_monsoon.values
b1, se1, ll1 = logit_fit(X1.values, y)
lr = 2 * (ll1 - ll0); pLR = chi2.sf(lr, 1); beta = b1[-1]; sb = se1[-1]
print(f'\nLogistic regression (city + month + channel + lead + tier controls): Goa x Jun-Aug odds ratio = {np.exp(beta):.2f} '
      f'(95% CI {np.exp(beta - 1.96 * sb):.2f} to {np.exp(beta + 1.96 * sb):.2f}); LR chi2 = {lr:.1f}, p = {pLR:.1e}')

# Post-selection guard: permutation test on the MAX z-score over all city x 3-month windows
cities = [c for c in a.property_city.unique()]
wins, labels = [], []
for c_ in cities:
    for s0 in range(1, 11):
        m = ((a.property_city == c_) & a.month.isin([s0, s0 + 1, s0 + 2])).values
        if m.sum() >= 100: wins.append(m); labels.append(f'{c_} {months[s0 - 1]}-{months[s0 + 1]}')
Mx = np.column_stack(wins).astype(np.float32); nw = Mx.sum(0)
def maxz(vec):
    k = vec @ Mx; z = (k / nw - BASE) / np.sqrt(BASE * (1 - BASE) / nw); return z.max(), z
zobs, zall = maxz(a.cancel.values.astype(np.float32))
B = 3000; ex = 0; yv = a.cancel.values.astype(np.float32)
for _ in range(B):
    zmax, _ = maxz(rng.permutation(yv)); ex += zmax >= zobs
print(f'Permutation test (search over {len(labels)} city x 3-month windows): observed best window = {labels[int(zall.argmax())]}, '
      f'z = {zobs:.2f}; permutation p = {(ex + 1) / (B + 1):.4f} (B={B}; smallest possible {1 / (B + 1):.4f})')
sec = np.sort(zall)[::-1][:5]; print('Top-5 window z-scores:', [(labels[i], round(float(zall[i]), 2)) for i in np.argsort(-zall)[:5]])
kk, nk = rr((a.property_city == 'Kochi') & M); kr, nr = rr((a.property_city == 'Kochi') & ~M)
t = [[kk, nk - kk], [kr, nr - kr]]
print(f'Secondary signal: Kochi Jun-Aug {kk}/{nk} = {kk / nk:.1%} vs Kochi other {kr}/{nr} = {kr / nr:.1%}, Fisher p = {fisher_exact(t)[1]:.3f} (only 3 cells, treat as a lead to check, not a finding)')
pd.DataFrame(rows3, columns=['hypothesis', 'rest_rate_pct', 'expected_rate_pct', 'observed_rate_pct', 'explained_share_pct']).round(2)\
  .to_csv(os.path.join(TAB, 'q3_hypothesis_tests.csv'), index=False)

# ---- Figure 2
fig = plt.figure(figsize=(11.5, 9.6)); _gs = fig.add_gridspec(2, 2, height_ratios=[1, 1])
axs = [fig.add_subplot(_gs[0, 0]), fig.add_subplot(_gs[0, 1]), fig.add_subplot(_gs[1, :])]
ax = axs[0]
ax.axvspan(5.5, 8.5, color='#fee0d2', alpha=.7)
ax.plot(range(1, 13), prof.Goa_rate, '-o', color='#cb181d', label='Goa'); ax.plot(range(1, 13), prof.Others_rate, '-s', color='#4a6fa5', label='Other 9 cities')
ax.axhline(BASE * 100, color='k', ls='--', lw=.8); ax.set_xticks(range(1, 13)); ax.set_xticklabels(months, fontsize=8)
ax.set_ylabel('Cancellation rate (%)'); ax.set_xlabel('Check-in month'); ax.legend(loc='upper left')
ax.set_ylim(13, 56)
for m_ in (6, 7, 8):
    if m_ == 7: ax.text(m_, prof.Goa_rate[m_] - 3.4, f'{prof.Goa_rate[m_]:.0f}%', ha='center', fontsize=8.5, color='#cb181d', fontweight='bold')
    else: ax.text(m_ + 0.12, prof.Goa_rate[m_] + 1.2, f'{prof.Goa_rate[m_]:.0f}%', ha='left', fontsize=8.5, color='#cb181d', fontweight='bold')
ax.set_title('A. Goa spikes only in Jun-Aug (shaded);\nSeptember is back to normal', fontsize=10.5)
ax = axs[1]
colors = ['#cb181d', '#fb9a99', '#9ecae1', '#c6dbef']; x = np.arange(4)
ax.bar(x, fc.rate * 100, color=colors, yerr=[(fc.rate - fc.ci_low) * 100, (fc.ci_high - fc.rate) * 100], capsize=4)
for i_, r_ in fc.iterrows(): ax.text(i_, r_.ci_high * 100 + 1, f'{r_.rate * 100:.1f}%\n({int(r_.cancels)}/{int(r_.n)})', ha='center', fontsize=8.5)
ax.set_xticks(x); ax.set_xticklabels(['Goa\nJun-Aug', 'Goa\nother months', 'Other cities\nJun-Aug', 'Other cities\nother months'], fontsize=8.5)
ax.set_ylim(0, 56); ax.set_ylabel('Cancellation rate (%), 95% CI')
ax.set_title(f'B. H3 city-and-season: Goa Jun-Aug differs from both\ncomparison groups (difference-in-differences = {did * 100:.0f}pp, descriptive)', fontsize=10.5)
ax = axs[2]
lab = ['Rest of\nplatform', 'Expected\nif S had\nplatform\nlead mix', 'Expected\nif S had\nplatform\nchannel mix', 'Expected\nif S had\nplatform\ntier mix', 'Expected\nlead x channel\nx tier', 'OBSERVED\nin S']
vals = [rest * 100] + [r_[2] for r_ in rows3 if r_[0] in ('H1 lead time mix', 'H2 channel mix', 'Extra: loyalty-tier mix', 'Combined lead x channel x tier mix')] + [obs * 100]
bars = ax.bar(range(6), vals, color=['#9ecae1'] * 5 + ['#cb181d'])
for i_, v_ in enumerate(vals): ax.text(i_, v_ + .8, f'{v_:.1f}%', ha='center', fontsize=9)
ax.set_xticks(range(6)); ax.set_xticklabels(lab, fontsize=9.5); ax.set_ylim(0, 52); ax.set_ylabel('Cancellation rate (%)')
ax.set_title('C. H1 and H2 explain about 0% of the gap:\nthe mix of S is the same as everywhere else', fontsize=10.5)
fig.suptitle('Figure 2. Diagnosis of the worst-rate slice (Goa, check-in June-August):\nthe gap is not explained by lead-time or channel mix (descriptive, single year; not a causal estimate)', fontsize=11.5, fontweight='bold', y=1.0)
fig.tight_layout(); fig.savefig(os.path.join(FIG, 'fig02_diagnosis.png'), dpi=190, bbox_inches='tight'); plt.close(fig)

# Q4 (recommendation sizing) lives in 04_case_study_q4_recommendation.py

print('\nDone. Tables ->', os.path.abspath(TAB), '| Figures ->', os.path.abspath(FIG))
