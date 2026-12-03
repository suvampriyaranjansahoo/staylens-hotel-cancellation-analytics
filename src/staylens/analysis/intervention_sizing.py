"""
Step 4: intervention sizing (Q4) and robustness checks.
Run (after data_quality.py):  python -m staylens.analysis.intervention_sizing [path/to/hotel_bookings_clean.csv]
Output: results/tables/q4_*.csv, results/figures/fig04_path-to-5pp.png, and a printed log of every number used in the report.

Why this script exists
  The first Q4 picked the worst-RATE slice (Goa Jun-Aug) and could only deliver 0.2-0.4pp of a 5pp target.
  Q2 shows rate and volume are different things, so the headline lever should be chosen by VOLUME x gap-to-benchmark.
  Impact ranges are anchored on INTERNAL benchmarks (what the platform already achieves in a comparable segment),
  not on arbitrary "remove X% of excess" guesses.
"""
import os, sys
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, fisher_exact
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from staylens.analysis.stats_core import n_per_arm, mde

from staylens.paths import ROOT
CSV = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'results', 'data', 'hotel_bookings_clean.csv')
TAB = os.path.join(ROOT, 'results', 'tables'); FIG = os.path.join(ROOT, 'results', 'figures')
os.makedirs(TAB, exist_ok=True); os.makedirs(FIG, exist_ok=True)
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 40)

df = pd.read_csv(CSV, keep_default_na=False, na_values=[''],
                 parse_dates=['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date', 'review_date'])
assert set(df.customer_loyalty_tier.unique()) == {'None', 'Silver', 'Gold', 'Platinum'}   # DQ7 guard
a = df[df.valid_strict].copy().reset_index(drop=True)
a['cancel'] = (a.booking_status == 'Cancelled').astype(int)
a['noshow'] = (a.booking_status == 'No-Show').astype(int)
a['month'] = a.checkin_date.dt.month
N, C = len(a), int(a.cancel.sum()); BASE = C / N
print(f'Analysis set N={N:,} cancellations={C:,} rate={BASE:.4%}')

LONG = a.lead_days >= 40
OTA = a.booking_channel == 'OTA'
DIRECT = a.booking_channel == 'Direct Website'
GOA_JJA = (a.property_city == 'Goa') & a.month.isin([6, 7, 8])

def rate(m): return a.cancel[m].sum() / m.sum()
def cnt(m): return int(a.cancel[m].sum()), int(m.sum())

# ------------------------------------------------------------------ 1. why a 40-day cut-off: rate by each lead value
print('\n--- 1. Cancellation rate by lead time (days) ---')
lt = a.groupby('lead_days').cancel.agg(['size', 'sum', 'mean']); lt.columns = ['n', 'cancels', 'rate']
print(lt.round(4)); lt.round(4).to_csv(os.path.join(TAB, 'q4_rate_by_lead_value.csv'))

print('\n--- 2. Channel x lead (long = 40+ days) ---')
ch = a.assign(long=np.where(LONG, 'Long 40+', 'Short <40')).groupby(['booking_channel', 'long']).cancel.agg(['size', 'sum', 'mean'])
ch.columns = ['n', 'cancels', 'rate']; print(ch.round(4)); ch.round(4).to_csv(os.path.join(TAB, 'q4_channel_by_long.csv'))

# ------------------------------------------------------------------ 2. headline lever: OTA bookings with 40+ days lead
T = OTA & LONG
kT, nT = cnt(T); rT = kT / nT
kD, nD = cnt(DIRECT & LONG); rD = kD / nD
print(f'\n--- 3. HEADLINE TARGET: OTA & lead >= 40d: n={nT:,} ({nT / N:.1%} of platform), {kT} cancellations ({kT / C:.1%} of all), rate {rT:.1%}')
print(f'    Internal benchmark: Direct Website & lead >= 40d: n={nD:,}, rate {rD:.1%}.  Gap = {(rT - rD) * 100:.1f}pp')
# Is the OTA-vs-Direct gap just a customer-mix effect?  Re-weight Direct (long lead) to the OTA (long lead) mix of tier and segment.
def adj_rate(target_mask, ref_mask, cols):
    """rate the REFERENCE group would have if it had the TARGET group's mix on `cols` (direct standardisation)."""
    t = a[target_mask].groupby(cols).size() / target_mask.sum()
    r = a[ref_mask].groupby(cols).cancel.mean()
    j = pd.concat([t.rename('w'), r.rename('r')], axis=1).dropna()
    return float((j.w * j.r).sum() / j.w.sum())
adj_tier = adj_rate(T, DIRECT & LONG, ['customer_loyalty_tier'])
adj_both = adj_rate(T, DIRECT & LONG, ['customer_loyalty_tier', 'customer_segment', 'property_type'])
print(f'    Direct-long re-weighted to OTA-long mix: tier only {adj_tier:.1%}; tier+segment+property type {adj_both:.1%} (unadjusted {rD:.1%}) -> the gap is not a mix effect')
odds, fp = fisher_exact([[kT, nT - kT], [kD, nD - kD]])
print(f'    OTA-long vs Direct-long: {rT:.1%} vs {rD:.1%}, Fisher p = {fp:.2e}, odds ratio {odds:.2f}')

# policy scenarios: capture share of the gap to the internal benchmark
rev_T = a.loc[T & (a.booking_status == 'Completed'), 'total_amount'].sum()
rev_all = a.loc[a.booking_status == 'Completed', 'total_amount'].sum()
excess_T = kT - rD * nT            # cancellations above the Direct benchmark rate
print(f'    Excess cancellations vs Direct benchmark = {kT} - {rD:.4f} x {nT} = {excess_T:.1f}')
print(f'    Realized revenue of segment = Rs {rev_T:,.0f} ({rev_T / rev_all:.1%} of platform realized revenue)')

def scenario(name, capture, lost_share):
    """capture: share of the gap to the Direct benchmark that the policy closes.
       pp_no_loss  = platform cut if no booking is lost (the headline impact).
       pp_stress   = CONSERVATIVE downside: lost_share of the segment's bookings never happen AND every one of them would have been a completed
                     stay, so they leave only the denominator (the rate can then even rise).
       breakeven   = the demand loss at which the policy stops lowering the platform RATE under that stress assumption.
       Revenue at risk is reported separately because it is the real cost of demand loss."""
    removed = capture * excess_T
    pp_no_loss = (BASE - (C - removed) / N) * 100
    pp_stress = (BASE - (C - removed) / (N - lost_share * nT)) * 100
    breakeven = removed * N / (C * nT)
    lost_rev = lost_share * rev_T
    return dict(scenario=name, capture_of_gap=capture, demand_lost=lost_share, cancellations_removed=removed,
                platform_rate_cut_pp=pp_no_loss, stress_pp_if_lost_were_completed=pp_stress, breakeven_demand_loss=breakeven,
                pct_of_5pp_target=pp_no_loss / 5 * 100, revenue_at_risk_Rs=lost_rev, revenue_at_risk_pct_platform=lost_rev / rev_all * 100)
rows = [scenario('LOW: close 25% of the gap; downside 15% demand loss', .25, .15),
        scenario('MID: close 50% of the gap; downside 10% demand loss', .50, .10),
        scenario('HIGH: close 100% (OTA matches Direct); downside 5% demand loss', 1.0, .05),
        ]
q4 = pd.DataFrame(rows); print('\n--- 4. Headline scenarios ---'); print(q4.round(3).to_string(index=False))
q4.round(4).to_csv(os.path.join(TAB, 'q4_headline_scenarios.csv'), index=False)
print(f'    Hard ceiling if EVERY OTA-long cancellation vanished: {kT / N * 100:.2f}pp')


# ------------------------------------------------------------------ 4b. sensitivity grid (conservative stress case)
print('\n--- 4b. Sensitivity: platform cut (pp) by share of the gap closed and demand lost (lost bookings assumed to be completed stays) ---')
grid = pd.DataFrame({f'{int(dl * 100)}% demand lost': {f'{int(cp * 100)}% of gap closed': scenario('', cp, dl)['stress_pp_if_lost_were_completed'] for cp in [.10, .25, .50, 1.0]} for dl in [0, .05, .10, .20]})
print(grid.round(2).to_string()); grid.round(3).to_csv(os.path.join(TAB, 'q4_sensitivity_grid.csv'))

# ------------------------------------------------------------------ 3. overlap-netted roadmap to the 5pp target
# Each booking is assigned to exactly ONE lever (first match in priority order) so nothing is double counted.
# Lever benchmarks are internal: the rate the platform already achieves on a comparable group.
print('\n--- 5. Overlap-netted roadmap (each booking in exactly one lever) ---')
bm_long_direct = rD
goa_floor = rate((a.property_city != 'Goa') & a.month.isin([6, 7, 8]))      # other cities, same months
gold_plat = rate(a.customer_loyalty_tier.isin(['Gold', 'Platinum']))
levers = []
assigned = pd.Series(False, index=a.index)
def lever(name, mask, benchmark):
    global assigned
    m = mask & ~assigned; assigned |= m
    k, n = cnt(m); r = k / n
    levers.append(dict(lever=name, n=n, cancels=k, rate=r, benchmark_rate=benchmark, excess_cancels=max(k - benchmark * n, 0)))
lever('L1  OTA, lead 40+ days: tiered refund', OTA & LONG, bm_long_direct)
lever('L2  Goa Jun-Aug: monsoon refund tier', GOA_JJA, goa_floor)
lever('L3  Other channels, lead 40+ days: same tiered refund', LONG, bm_long_direct)
lever('L4  Remaining tier-None guests: loyalty sign-up nudge', a.customer_loyalty_tier == 'None', gold_plat)
roadmap = pd.DataFrame(levers)
for cap, label in [(.25, 'low'), (.5, 'mid'), (1.0, 'high')]:
    roadmap[f'pp_{label}'] = cap * roadmap.excess_cancels / N * 100
print(roadmap.round(4).to_string(index=False))
tot = {l: roadmap[f'pp_{l}'].sum() for l in ['low', 'mid', 'high']}
print('Total platform cut (pp): ' + ', '.join(f'{k} capture = {v:.2f}' for k, v in tot.items()))
print(f'  => at 100% capture of every internal-benchmark gap the roadmap gives {tot["high"]:.2f}pp; 5pp is NOT reachable from internal benchmarks alone.')
print(f'  Platform rate after roadmap: low {BASE * 100 - tot["low"]:.1f}%, mid {BASE * 100 - tot["mid"]:.1f}%, high {BASE * 100 - tot["high"]:.1f}% (target 14.2%, industry 12%)')
roadmap.round(5).to_csv(os.path.join(TAB, 'q4_roadmap.csv'), index=False)

# ------------------------------------------------------------------ 4. Goa: is it a city effect or one or two properties?
print('\n--- 6. Goa Jun-Aug by property (is it a city effect?) ---')
g = a[a.property_city == 'Goa'].assign(jja=lambda d: d.month.isin([6, 7, 8]))
pp = g.groupby(['property_id', 'jja']).cancel.agg(['size', 'sum', 'mean']).unstack('jja')
pp.columns = ['n_other', 'n_jja', 'k_other', 'k_jja', 'rate_other', 'rate_jja']
pp['uplift_pp'] = (pp.rate_jja - pp.rate_other) * 100
print(pp.round(3).to_string()); pp.round(4).to_csv(os.path.join(TAB, 'q4_goa_by_property.csv'))
big = pp[pp.n_jja >= 30]
tab = np.array([big.k_jja, big.n_jja - big.k_jja]).T
chi_p = chi2_contingency(tab)[1]
print(f'Homogeneity of the JJA rate across the {len(big)} Goa properties with n>=30: chi-square p = {chi_p:.2f} (high p = no evidence that one property drives it)')
print(f'Every Goa property is higher in Jun-Aug than in its own other months: {(pp.uplift_pp > 0).sum()} of {len(pp)}')

# ------------------------------------------------------------------ 5. cleaning sensitivity
print('\n--- 7. Sensitivity to the DQ2 cleaning choice ---')
sens = []
for lbl, d in [('Analysis set (DQ1+DQ2+DQ3 excluded)', df[df.valid_strict]), ('DQ2 rows kept (DQ1+DQ3 excluded)', df[df.valid_core]), ('Raw 12,000 rows', df)]:
    c_ = (d.booking_status == 'Cancelled')
    gj = (d.property_city == 'Goa') & d.checkin_date.dt.month.isin([6, 7, 8])
    lead = (d.checkin_date - d.booking_date).dt.days
    ot = (d.booking_channel == 'OTA') & (lead >= 40); di = (d.booking_channel == 'Direct Website') & (lead >= 40)
    sens.append(dict(version=lbl, n=len(d), platform_rate=c_.mean(), goa_jja_rate=c_[gj].mean(), goa_jja_n=int(gj.sum()),
                     ota_long_rate=c_[ot].mean(), ota_long_n=int(ot.sum()), direct_long_rate=c_[di].mean()))
sens = pd.DataFrame(sens); print(sens.round(4).to_string(index=False)); sens.round(4).to_csv(os.path.join(TAB, 'q4_sensitivity.csv'), index=False)

# ------------------------------------------------------------------ 6. pilot design: sample size and duration
print('\n--- 8. Pilot sizing (two-sided alpha 0.05, power 80%, equal arms) ---')
# n_per_arm() and mde() live in stats_core.py so tests can cross-check them against independent calculations.
pil = []
for lbl, p1, p2, vol in [('OTA 40+ days: rate falls from 26.8% to 22.8% (4pp)', rT, rT - .04, nT),
                         ('OTA 40+ days: rate falls from 26.8% to 20.1% (halves the gap to Direct)', rT, (rT + rD) / 2, nT),
                         ('Goa Jun-Aug: rate falls from 43.3% to 30%', rate(GOA_JJA), .30, int(GOA_JJA.sum()))]:
    n = n_per_arm(p1, p2); weeks = 2 * n / (vol / 52)
    pil.append(dict(test=lbl, n_per_arm=n, total_bookings=2 * n, annual_volume=vol, weeks_to_complete=weeks))
pil = pd.DataFrame(pil); print(pil.round(1).to_string(index=False)); pil.round(1).to_csv(os.path.join(TAB, 'q4_pilot_power.csv'), index=False)

n26 = nT / 52 * 26 / 2
print(f'Randomised 26-week OTA-long pilot: {nT / 52 * 26:.0f} bookings = {n26:.0f} per arm -> minimum detectable drop = {mde(rT, n26) * 100:.1f}pp (a 4pp effect is NOT detectable)')
n26g = GOA_JJA.sum() / 13 * 13 / 2
print(f'Goa Jun-Aug (one 13-week season, {GOA_JJA.sum()} bookings, {n26g:.0f} per arm) -> minimum detectable drop = {mde(rate(GOA_JJA), n26g) * 100:.1f}pp')
pd.DataFrame([dict(test='OTA-long, 26 weeks, randomised', per_arm=round(n26), mde_pp=mde(rT, n26) * 100),
              dict(test='Goa Jun-Aug season, randomised', per_arm=round(n26g), mde_pp=mde(rate(GOA_JJA), n26g) * 100)]).round(2).to_csv(os.path.join(TAB, 'q4_pilot_mde.csv'), index=False)

# ------------------------------------------------------------------ 7. no-show guardrail baseline
print('\n--- 9. No-Show guardrail baseline ---')
ns_T = a.noshow[T].mean(); ns_all = a.noshow.mean()
print(f'No-Show rate: OTA-long {ns_T:.2%} vs platform {ns_all:.2%}. Guardrail: stop the pilot if OTA-long No-Show rises by more than 2pp above {ns_T:.1%} (i.e. cancellations are turning into no-shows).')

# ------------------------------------------------------------------ figure 4
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={'width_ratios': [1, 1.15]})
# A: where the cancellations are (volume) vs the worst-rate slice
labs = ['Goa Jun-Aug\n(worst rate)', 'OTA, 40+ days\n(headline lever)', 'Tier None\n(all)', 'Lead 40+ days\n(all)']
masks = [GOA_JJA, T, a.customer_loyalty_tier == 'None', LONG]
ks = [cnt(m)[0] for m in masks]; rs = [rate(m) * 100 for m in masks]
cols = ['#9aa5b1', '#c0392b', '#9aa5b1', '#9aa5b1']
b = ax1.bar(labs, ks, color=cols)
for r_, k_, rt in zip(b, ks, rs): ax1.text(r_.get_x() + r_.get_width() / 2, k_ + 12, f'{k_}\n({rt:.0f}% rate)', ha='center', fontsize=9)
ax1.set_ylabel('Cancellations in 2024 (count)'); ax1.set_ylim(0, max(ks) * 1.22)
ax1.set_title('A. Goa Jun-Aug has the worst rate but the fewest cancellations;\nOTA 40+ days holds 3.9x as many (groups overlap, not additive)', fontsize=10.5, fontweight='bold')
ax1.spines[['top', 'right']].set_visible(False)
# B: cumulative roadmap
x = np.arange(len(roadmap)); w = .26
for i, (lbl, col) in enumerate([('low', '#c9d6e3'), ('mid', '#6f9bc7'), ('high', '#1f4e79')]):
    ax2.bar(x + (i - 1) * w, roadmap[f'pp_{lbl}'], w, color=col, label=f'{ {"low": 25, "mid": 50, "high": 100}[lbl]}% of gap closed')
ax2.set_xticks(x); ax2.set_xticklabels(['L1 OTA\n40+ d', 'L2 Goa\nJun-Aug', 'L3 other ch.\n40+ d', 'L4 tier None\nnudge*'])
ax2.set_ylabel('Platform cancel rate reduction (pp)')
ax2.set_title(f'B. Non-overlapping roadmap: {tot["low"]:.1f} to {tot["mid"]:.1f}pp realistic, {tot["high"]:.1f}pp ceiling\n(target = 5pp; each booking counted once)', fontsize=10.5, fontweight='bold')
ax2.legend(fontsize=8.5, title='Share of benchmark gap closed', loc='upper left')
ax2.text(0.99, -0.2, '*L4 is correlational: loyalty tier is a customer trait, not a policy we control', transform=ax2.transAxes, ha='right', fontsize=8, style='italic'); ax2.spines[['top', 'right']].set_visible(False)
fig.suptitle('Figure 4. Recommendation sizing: target volume x gap-to-benchmark, not the highest rate', fontsize=12, fontweight='bold')
fig.tight_layout(); fig.savefig(os.path.join(FIG, 'fig04_path-to-5pp.png'), dpi=190, bbox_inches='tight')
# The two panels are also written on their own (used in the report appendix and the deck), so every committed figure has a producer.
fig.canvas.draw()
for ax_, name in [(ax1, 'fig04a_recommendation-sizing.png'), (ax2, 'fig04b_roadmap-appendix.png')]:
    box = ax_.get_tightbbox(fig.canvas.get_renderer()).transformed(fig.dpi_scale_trans.inverted()).padded(0.08)
    fig.savefig(os.path.join(FIG, name), dpi=190, bbox_inches=box)
plt.close(fig)
print('\nDone.')
