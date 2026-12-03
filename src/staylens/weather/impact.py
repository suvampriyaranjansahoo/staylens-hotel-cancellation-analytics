"""
Weather impact on cancellations (Open-Meteo ERA5).

Question: do heavy-rain or extreme-temperature CHECK-IN days go with more cancellations / no-shows
for Goa and Manali bookings with check-in in 2024?

Run (needs internet the first time; responses are cached in data/external/era5 so later runs work offline):
    python -m staylens.weather.impact --csv data/raw/hotel_bookings.csv
Test the pipeline with FAKE weather (no internet, results are NOT real):
    python -m staylens.weather.impact --csv data/raw/hotel_bookings.csv --mock

Pipeline: load + clean bookings -> one Open-Meteo ERA5 call per CITY for all of 2024 (cached, retried,
validated) -> left-merge weather onto bookings by (city, check-in date) -> flag weather extremes using each
city's own full-year distribution -> compare rates (Fisher, Wilson/Newcombe CIs, logistic regression with city and
month controls) -> figure + auto-drafted insight.
"""
import argparse, json, os, sys, time
import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from scipy.stats import fisher_exact

from staylens.paths import ROOT
URL = 'https://archive-api.open-meteo.com/v1/era5'
YEAR = 2024
START, END = f'{YEAR}-01-01', f'{YEAR}-12-31'
# City centres (approximate). Open-Meteo snaps to its ~0.25 degree ERA5 grid, so street-level accuracy is not needed.
CITIES = {'Goa': (15.4909, 73.8278),      # Panaji
          'Manali': (32.2396, 77.1887)}
DAILY = 'precipitation_sum,temperature_2m_max'
TIMEOUT = (5, 30)                          # (connect, read) seconds
# Thresholds are fixed BEFORE looking at any result. Percentiles are taken over each city's FULL 2024 daily series
# (not only booked days) so a booking-heavy season cannot move the cut-off.
RAIN_PCT, HOT_PCT, COLD_PCT = 90, 90, 10
MIN_RAIN_MM = 2.5                          # a 'heavy rain day' can never be a dry day (guard for very dry cities)
IMD_BINS = [-np.inf, 2.5, 15.6, 64.5, np.inf]
IMD_LABELS = ['Dry / very light (<2.5 mm)', 'Light (2.5-15.5)', 'Moderate (15.6-64.4)', 'Heavy+ (>=64.5)']  # IMD daily classes


# =========================================================================== bookings
def load_bookings(csv_path):
    """Raw CSV -> analysis rows: Goa/Manali, check-in in 2024, passing rule_ids 1, 2, 3."""
    df = pd.read_csv(csv_path, keep_default_na=False, na_values=[''])          # DQ7: keep the 'None' loyalty tier
    for c in ['customer_signup_date', 'booking_date', 'checkin_date', 'checkout_date']:
        df[c] = pd.to_datetime(df[c], format='%Y-%m-%d')
    valid = ~((df.checkout_date <= df.checkin_date) | (df.booking_date < df.customer_signup_date) | (df.num_rooms == 0))
    n_valid_platform = int(valid.sum())                                        # denominator for 'pp of the platform rate'
    b = df[valid & df.property_city.isin(CITIES) & (df.checkin_date.dt.year == YEAR)].copy()
    b['checkin_date'] = b.checkin_date.dt.normalize()                          # pure dates: the merge key
    b['cancel'] = (b.booking_status == 'Cancelled').astype(int)
    b['noshow'] = (b.booking_status == 'No-Show').astype(int)
    b['month'] = b.checkin_date.dt.month
    print(f'Bookings in scope: {len(b)} (of {len(df)} rows; {len(df) - int(valid.sum())} failed rule_id 1/2/3). '
          f'Unique city+date pairs: {b[["property_city", "checkin_date"]].drop_duplicates().shape[0]}')
    print(b.groupby('property_city').booking_status.value_counts().unstack(fill_value=0).to_string())
    return b, n_valid_platform


# =========================================================================== API layer
def make_session():
    s = requests.Session()
    retry = Retry(total=3, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=['GET'])
    s.mount('https://', HTTPAdapter(max_retries=retry))
    return s


def parse_daily(payload, start, end):
    """Validate an Open-Meteo response and return one row per day. Raises ValueError on a malformed payload."""
    if not isinstance(payload, dict) or payload.get('error'):
        raise ValueError(f"API error: {payload.get('reason') if isinstance(payload, dict) else payload!r}")
    daily = payload.get('daily')
    if not isinstance(daily, dict) or 'time' not in daily:
        raise ValueError('response has no daily block')
    t = pd.to_datetime(pd.Series(daily['time']), format='%Y-%m-%d').dt.normalize()
    n = len(t)
    pr = pd.to_numeric(pd.Series(daily.get('precipitation_sum', [None] * n)), errors='coerce')   # None -> NaN, never a crash
    tx = pd.to_numeric(pd.Series(daily.get('temperature_2m_max', [None] * n)), errors='coerce')
    if not (len(pr) == len(tx) == n):
        raise ValueError('daily arrays have different lengths')
    expected = (pd.Timestamp(end) - pd.Timestamp(start)).days + 1
    if n != expected:
        print(f'  [WARN] expected {expected} days, got {n}')
    return pd.DataFrame({'checkin_date': t, 'precip_mm': pr, 'tmax_c': tx})


def fetch_city(session, city, lat, lon, start=START, end=END):
    """One request per city for the whole date range. Returns (raw_payload, error_message). Never raises."""
    params = dict(latitude=lat, longitude=lon, start_date=start, end_date=end, daily=DAILY, timezone='Asia/Kolkata')
    # timezone is REQUIRED by Open-Meteo whenever `daily` is requested; the bare endpoint URL leaves it out.
    try:
        r = session.get(URL, params=params, timeout=TIMEOUT)
        if r.status_code >= 400:
            try: reason = r.json().get('reason', r.text[:150])
            except Exception: reason = r.text[:150]
            return None, f'HTTP {r.status_code}: {reason}'
        return r.json(), None
    except requests.exceptions.Timeout:
        return None, 'timed out'
    except (requests.exceptions.RequestException, ValueError) as e:      # connection errors, retry exhaustion, bad JSON
        return None, f'{type(e).__name__}: {str(e)[:150]}'


def get_city_weather(session, city, lat, lon, cache_dir, refresh=False, offline=False):
    """Cache first, then API; falls back to a stale cache if the API fails. Returns a DataFrame or None."""
    path = os.path.join(cache_dir, f'era5_{city.lower()}_{START}_{END}.json')
    payload, source = None, None
    if os.path.exists(path) and not refresh:
        with open(path, encoding='utf-8') as f: payload, source = json.load(f)['response'], 'cache'
    elif not offline:
        payload, err = fetch_city(session, city, lat, lon)
        if payload is not None:
            os.makedirs(cache_dir, exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'city': city, 'lat': lat, 'lon': lon, 'fetched_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'response': payload}, f)
            source = 'api'
        else:
            print(f'  [WARN] {city}: API failed ({err})')
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f: payload, source = json.load(f)['response'], 'stale cache'
    if payload is None:
        print(f'  [WARN] {city}: no weather available (no cache, API unavailable). Its bookings will be reported as unmatched.')
        return None
    try:
        w = parse_daily(payload, START, END)
    except ValueError as e:
        print(f'  [WARN] {city}: unusable response ({e})')
        return None
    w.insert(0, 'property_city', city)
    print(f'  {city}: {len(w)} days from {source}; missing rain {int(w.precip_mm.isna().sum())}, missing tmax {int(w.tmax_c.isna().sum())}')
    return w


# =========================================================================== merge + flags
def merge_weather(b, w):
    """Left merge on (city, check-in DATE). Both keys are normalised dates; the right side must be unique per key."""
    n0 = len(b)
    m = b.merge(w, on=['property_city', 'checkin_date'], how='left', validate='many_to_one')
    assert len(m) == n0, 'merge changed the row count (duplicate weather keys?)'
    return m


def add_flags(m, w):
    thr = {}
    for city, g in w.groupby('property_city'):
        thr[city] = dict(rain=max(float(np.nanpercentile(g.precip_mm, RAIN_PCT)), MIN_RAIN_MM),
                         hot=float(np.nanpercentile(g.tmax_c, HOT_PCT)), cold=float(np.nanpercentile(g.tmax_c, COLD_PCT)))
    m = m.copy()
    city = m.property_city
    rain_thr, hot_thr, cold_thr = (city.map({c: v[k] for c, v in thr.items()}) for k in ('rain', 'hot', 'cold'))
    m['heavy_rain'] = (m.precip_mm >= rain_thr).astype('boolean').mask(m.precip_mm.isna())    # <NA> when weather is missing
    m['hot'] = (m.tmax_c >= hot_thr).astype('boolean').mask(m.tmax_c.isna())
    m['cold'] = (m.tmax_c <= cold_thr).astype('boolean').mask(m.tmax_c.isna())
    m['imd_class'] = pd.cut(m.precip_mm, IMD_BINS, labels=IMD_LABELS, right=False)
    return m, thr


# =========================================================================== statistics
def wilson(k, n, z=1.96):
    if n == 0: return (np.nan, np.nan)
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def newcombe_rd(k1, n1, k2, n2):
    """Risk difference (group1 - group2) with a Newcombe hybrid-score 95% CI."""
    p1, p2 = k1 / n1, k2 / n2; l1, u1 = wilson(k1, n1); l2, u2 = wilson(k2, n2)
    d = p1 - p2
    return d, d - np.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + np.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)


def logit_fit(X, y, iters=60):
    """Plain IRLS logistic regression (no statsmodels). Returns coefficients, standard errors, log-likelihood."""
    X = np.column_stack([np.ones(len(X)), np.asarray(X, float)]); y = np.asarray(y, float); b = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30))); W = p * (1 - p)
        H = X.T @ (X * W[:, None]) + 1e-6 * np.eye(len(b))
        step = np.linalg.solve(H, X.T @ (y - p)); b += step
        if np.abs(step).max() < 1e-8: break
    p = np.clip(1 / (1 + np.exp(-np.clip(X @ b, -30, 30))), 1e-12, 1 - 1e-12)
    return b, np.sqrt(np.diag(np.linalg.inv(H))), float(np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))


def design(d, flag, month_fe):
    X = pd.get_dummies(d['property_city'].astype(str), drop_first=True, dtype=float)
    if month_fe: X = X.join(pd.get_dummies(d['month'].astype(str), prefix='m', drop_first=True, dtype=float))
    X[flag] = d[flag].astype(float)
    return X


def compare(d, flag, outcome, label, scope):
    e, r = d[d[flag] == True], d[d[flag] == False]
    if len(e) == 0 or len(r) == 0: return None
    k1, n1, k2, n2 = int(e[outcome].sum()), len(e), int(r[outcome].sum()), len(r)
    rd, lo, hi = newcombe_rd(k1, n1, k2, n2)
    p = fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]
    rr = (k1 / n1) / (k2 / n2) if k2 > 0 else np.nan
    return dict(outcome=outcome, exposure=label, scope=scope, n_exposed=n1, k_exposed=k1, rate_exposed=k1 / n1, n_ref=n2, k_ref=k2,
                rate_ref=k2 / n2, rd_pp=rd * 100, rd_lo_pp=lo * 100, rd_hi_pp=hi * 100, rr=rr, fisher_p=p)


def holm(pvals):
    order = np.argsort(pvals); m = len(pvals); adj = np.empty(m); running = 0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i]); adj[i] = min(1.0, running)
    return adj


def analyse(m, thr, n_platform):
    d = m.dropna(subset=['precip_mm', 'tmax_c']).copy()
    for f in ['heavy_rain', 'hot', 'cold']: d[f] = d[f].astype(bool)
    rows = []
    for flag, label in [('heavy_rain', 'Heavy rain (>= city P90)'), ('hot', 'Hot (>= city P90 tmax)'), ('cold', 'Cold (<= city P10 tmax)')]:
        for outcome in ['cancel', 'noshow']:
            for scope, sub in [('Pooled', d)] + [(c, d[d.property_city == c]) for c in sorted(d.property_city.unique())]:
                r = compare(sub, flag, outcome, label, scope)
                if r: rows.append(r)
    res = pd.DataFrame(rows)
    pooled_cancel = res[(res.scope == 'Pooled') & (res.outcome == 'cancel')]
    res['holm_p_family_of_3_pooled_cancel'] = np.nan
    if len(pooled_cancel): res.loc[pooled_cancel.index, 'holm_p_family_of_3_pooled_cancel'] = holm(pooled_cancel.fisher_p.values)

    # model A: city control only | model B: city + month controls (removes the calendar/season)
    out = dict(n_analysed=len(d), n_dropped_no_weather=len(m) - len(d))
    y = d.cancel.values
    for tag, fe in [('city', False), ('city_month', True)]:
        X = design(d, 'heavy_rain', fe); b, se, _ = logit_fit(X.values, y); k = X.columns.get_loc('heavy_rain') + 1
        out[f'or_{tag}'] = float(np.exp(b[k])); out[f'or_{tag}_lo'] = float(np.exp(b[k] - 1.96 * se[k])); out[f'or_{tag}_hi'] = float(np.exp(b[k] + 1.96 * se[k]))
        if fe:   # season-adjusted attributable cancellations: switch heavy_rain off for the flagged rows and see what the model predicts
            Xv = np.column_stack([np.ones(len(X)), X.values]); on = d.heavy_rain.values
            X0 = Xv.copy(); X0[:, k] = 0
            def attrib(coef):
                bb = b.copy(); bb[k] = coef
                return float((1 / (1 + np.exp(-Xv[on] @ bb)) - 1 / (1 + np.exp(-X0[on] @ bb))).sum())
            out['attrib_cancels_adj'] = attrib(b[k])
            out['attrib_cancels_lo'] = attrib(b[k] - 1.96 * se[k]); out['attrib_cancels_hi'] = attrib(b[k] + 1.96 * se[k])
    ex = res[(res.scope == 'Pooled') & (res.outcome == 'cancel') & (res.exposure.str.startswith('Heavy'))].iloc[0]
    out['attrib_cancels_raw'] = float((ex.rate_exposed - ex.rate_ref) * ex.n_exposed)
    out['attrib_pp_raw'] = out['attrib_cancels_raw'] / n_platform * 100
    out['attrib_pp_adj'] = out['attrib_cancels_adj'] / n_platform * 100
    out['attrib_pp_lo'] = out['attrib_cancels_lo'] / n_platform * 100; out['attrib_pp_hi'] = out['attrib_cancels_hi'] / n_platform * 100
    out['share_explained_by_calendar'] = np.nan
    if out['or_city'] > 1.05:                      # only meaningful when there is a raw association to explain
        sh = 1 - np.log(out['or_city_month']) / np.log(out['or_city'])
        out['share_explained_by_calendar'] = float(sh) if 0 <= sh <= 1 else np.nan   # outside 0-1 = the control reversed it
    # within-season contrast: Goa June-August only (the Step 2 hotspot), heavy-rain days vs other days of the same months
    if 'Goa' in d.property_city.values:
        g = d[(d.property_city == 'Goa') & d.month.isin([6, 7, 8])]
        out['goa_monsoon'] = compare(g, 'heavy_rain', 'cancel', 'Heavy rain within Goa Jun-Aug', 'Goa Jun-Aug')
    # dose response by IMD class
    dr = d.groupby(['property_city', 'imd_class'], observed=True).agg(n=('cancel', 'size'), cancels=('cancel', 'sum'), noshows=('noshow', 'sum')).reset_index()
    dr['cancel_rate'] = dr.cancels / dr.n
    return res, out, dr, d


# =========================================================================== cluster-robust check
# Every booking on the same city and check-in date shares ONE weather value, so bookings are not independent draws:
# the effective sample for a weather effect is the number of DAYS, not bookings. Fisher and the plain logit above treat
# each booking as independent, which makes their intervals too narrow. The two functions below redo the pooled and
# per-city heavy-rain comparison with the check-in day as the unit of resampling.
CLUSTER = ['property_city', 'checkin_date']


def cluster_bootstrap_rd(d, flag='heavy_rain', outcome='cancel', n_boot=5000, seed=42):
    """Risk difference (flagged minus other days) with a percentile CI from resampling whole check-in days.
    The flag is constant within a city-date cluster, so each cluster is entirely exposed or entirely reference."""
    g = d.groupby(CLUSTER).agg(n=(outcome, 'size'), k=(outcome, 'sum'), exp=(flag, 'max')).reset_index()
    n, k, e = g.n.values.astype(float), g.k.values.astype(float), g.exp.values.astype(bool)
    ne, ke, nr, kr = n * e, k * e, n * ~e, k * ~e
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n_boot, len(g)))
    NE, KE, NR, KR = ne[idx].sum(1), ke[idx].sum(1), nr[idx].sum(1), kr[idx].sum(1)
    ok = (NE > 0) & (NR > 0)
    rd = np.where(ok, KE / np.where(NE > 0, NE, 1) - KR / np.where(NR > 0, NR, 1), np.nan)[ok] * 100
    point = (ke.sum() / ne.sum() - kr.sum() / nr.sum()) * 100 if ne.sum() and nr.sum() else np.nan
    lo, hi = np.percentile(rd, [2.5, 97.5])
    boot_p = min(1.0, 2 * min((rd <= 0).mean(), (rd >= 0).mean()))
    return dict(rd_pp=point, boot_lo_pp=lo, boot_hi_pp=hi, boot_p=boot_p, n_bookings=int(n.sum()), n_clusters=len(g),
                n_exposed_clusters=int(e.sum()), bookings_per_cluster=float(n.mean()), n_boot=n_boot)


def logit_cluster_vcov(X, y, b, groups):
    """Cluster-robust (sandwich) covariance for logistic regression, with the usual small-sample factor."""
    Xc = np.column_stack([np.ones(len(X)), np.asarray(X, float)]); y = np.asarray(y, float)
    p = 1 / (1 + np.exp(-np.clip(Xc @ b, -30, 30)))
    bread = np.linalg.inv(Xc.T @ (Xc * (p * (1 - p))[:, None]) + 1e-6 * np.eye(Xc.shape[1]))
    codes, _ = pd.factorize(groups); G = codes.max() + 1
    S = np.zeros((G, Xc.shape[1])); np.add.at(S, codes, Xc * (y - p)[:, None])
    n, k = Xc.shape
    return (G / (G - 1)) * ((n - 1) / (n - k)) * bread @ (S.T @ S) @ bread


def cluster_robustness(d, n_boot=5000, seed=42):
    """One row per scope (Pooled and each city): naive Newcombe CI, day-clustered bootstrap CI, and the city+month
    adjusted odds ratio with naive and cluster-robust CIs. `verdict` says plainly whether the heavy-rain result survives."""
    rows = []
    for scope, sub in [('Pooled', d)] + [(c, d[d.property_city == c]) for c in sorted(d.property_city.unique())]:
        e, r = sub[sub.heavy_rain], sub[~sub.heavy_rain]
        if len(e) == 0 or len(r) == 0: continue
        _, nlo, nhi = newcombe_rd(int(e.cancel.sum()), len(e), int(r.cancel.sum()), len(r))
        row = cluster_bootstrap_rd(sub, n_boot=n_boot, seed=seed)
        row.update(scope=scope, naive_lo_pp=nlo * 100, naive_hi_pp=nhi * 100)
        row['ci_width_ratio'] = (row['boot_hi_pp'] - row['boot_lo_pp']) / ((nhi - nlo) * 100)
        if scope == 'Pooled':
            X = design(sub, 'heavy_rain', True); b, se, _ = logit_fit(X.values, sub.cancel.values); k = X.columns.get_loc('heavy_rain') + 1
            se_c = np.sqrt(np.diag(logit_cluster_vcov(X.values, sub.cancel.values, b, sub[CLUSTER].astype(str).agg('|'.join, axis=1))))[k]
            row.update(or_city_month=float(np.exp(b[k])), or_naive_lo=float(np.exp(b[k] - 1.96 * se[k])), or_naive_hi=float(np.exp(b[k] + 1.96 * se[k])),
                       or_cluster_lo=float(np.exp(b[k] - 1.96 * se_c)), or_cluster_hi=float(np.exp(b[k] + 1.96 * se_c)))
        row['survives'] = bool(row['boot_lo_pp'] > 0 and (scope != 'Pooled' or row['or_cluster_lo'] > 1))
        row['verdict'] = ('association survives day-level clustering' if row['survives']
                          else 'cannot be told apart from no effect once days are the unit of analysis')
        rows.append(row)
    cols = ['scope', 'n_bookings', 'n_clusters', 'n_exposed_clusters', 'bookings_per_cluster', 'rd_pp', 'naive_lo_pp', 'naive_hi_pp',
            'boot_lo_pp', 'boot_hi_pp', 'ci_width_ratio', 'boot_p', 'n_boot', 'or_city_month', 'or_naive_lo', 'or_naive_hi',
            'or_cluster_lo', 'or_cluster_hi', 'survives', 'verdict']
    return pd.DataFrame(rows).reindex(columns=cols)


# =========================================================================== figure + insight
def make_figure(d, w, path, mock=False):
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    d = d.copy(); d['cond'] = np.where(d.heavy_rain, 'Heavy rain', np.where(d.hot, 'Hot', np.where(d.cold, 'Cold', 'Normal')))
    cities = sorted(d.property_city.unique()); conds = ['Normal', 'Heavy rain', 'Hot', 'Cold']
    fig, axs = plt.subplots(1, 1 + len(cities), figsize=(5.2 * (1 + len(cities)), 4.8), gridspec_kw={'width_ratios': [1.5] + [1] * len(cities)})
    ax = axs[0]; w_ = 0.38
    for i, c in enumerate(cities):
        rates, errs, ns = [], [[], []], []
        for cd in conds:
            s = d[(d.property_city == c) & (d.cond == cd)]; k, n = int(s.cancel.sum()), len(s)
            p = k / n if n else np.nan; lo, hi = wilson(k, n)
            rates.append(p * 100 if n else 0); errs[0].append((p - lo) * 100 if n else 0); errs[1].append((hi - p) * 100 if n else 0); ns.append(n)
        x = np.arange(4) + (i - 0.5) * w_
        ax.bar(x, rates, w_, yerr=errs, capsize=3, label=c, color=['#c0392b', '#2471a3'][i % 2], alpha=.85)
        for xi, r, eh, n in zip(x, rates, errs[1], ns): ax.text(xi, r + eh + 1.2, f'n={n}', ha='center', fontsize=7.5, va='bottom')   # above the CI whisker
    ax.set_xticks(range(4)); ax.set_xticklabels(conds); ax.set_ylabel('Cancellation rate (%) with 95% CI'); ax.legend()
    ax.set_title('A. Cancellation rate by weather on the check-in date'); ax.set_ylim(0, 75)
    for ax, c in zip(axs[1:], cities):
        wc = w[w.property_city == c].copy(); wc['month'] = wc.checkin_date.dt.month
        rain = wc.groupby('month').precip_mm.mean()
        s = d[d.property_city == c].groupby('month').cancel.agg(['mean', 'size']); s = s.reindex(range(1, 13))
        ax.bar(rain.index, rain.values, color='#aed6f1'); ax.set_ylabel('Mean daily rain (mm)'); ax.set_xlabel('Check-in month')
        ax2 = ax.twinx(); ax2.plot(s.index, s['mean'] * 100, 'o-', color='#c0392b'); ax2.set_ylabel('Cancellation rate (%)', color='#c0392b')
        ax.set_xticks(range(1, 13)); ax.set_title(f'{"BC"[list(cities).index(c)]}. {c}: monthly rain (bars) vs cancel rate (line)')
    fig.suptitle(('MOCK DATA - NOT REAL WEATHER. ' if mock else '') + 'Weather vs cancellations, check-ins in 2024', fontsize=11, fontweight='bold', color='red' if mock else 'black')
    fig.tight_layout(); fig.savefig(path, dpi=170, bbox_inches='tight'); plt.close(fig)


def pct(x): return f'{x * 100:.1f}%'


def draft_insight(res, out, thr, mock=False):
    """Drafts the 3-4 sentence insight from the numbers. Wording follows the evidence (it never claims an effect that is not there)."""
    h = res[(res.scope == 'Pooled') & (res.outcome == 'cancel') & (res.exposure.str.startswith('Heavy'))].iloc[0]
    tag = 'MOCK RESULT - NOT REAL. ' if mock else ''
    raw_sig = h.fisher_p < 0.05
    adj_sig = out['or_city_month_lo'] > 1 or out['or_city_month_hi'] < 1
    verdict = 'higher' if (h.rd_pp > 0 and raw_sig) else ('lower' if (h.rd_pp < 0 and raw_sig) else 'not detectably different')
    s1 = ("On heavy-rain check-in days (daily rain at or above each city's own 90th percentile: " +
          ', '.join(f"{c} >= {v['rain']:.1f} mm" for c, v in thr.items()) +
          f"; n = {int(h.n_exposed)} bookings) {pct(h.rate_exposed)} of bookings were cancelled versus {pct(h.rate_ref)} on other days, "
          f"which is {verdict} ({h.rd_pp:+.1f}pp, 95% CI {h.rd_lo_pp:+.1f} to {h.rd_hi_pp:+.1f}; relative risk {h.rr:.2f}; Fisher p = {h.fisher_p:.3g}).")
    ocm = f"{out['or_city_month']:.2f} (95% CI {out['or_city_month_lo']:.2f} to {out['or_city_month_hi']:.2f})"
    if raw_sig and adj_sig:
        s2 = f"The association survives a month control (odds ratio {ocm}, against {out['or_city']:.2f} with city only), so it is not just seasonality"
        sh = out.get('share_explained_by_calendar', np.nan)
        if not np.isnan(sh): s2 += f"; the calendar still accounts for about {sh * 100:.0f}% of the raw log-odds"
    elif raw_sig:
        s2 = (f"But most of that is season rather than the day's rain: with month controlled the odds ratio is {ocm}, which cannot be told apart from 1 "
              f"(it was {out['or_city']:.2f} with city only)")
    else:
        s2 = f"Controlling for city and month does not change the picture (odds ratio {ocm})"
    gm = out.get('goa_monsoon')
    if gm: s2 += (f"; within Goa June-August alone, heavy-rain days cancelled at {pct(gm['rate_exposed'])} (n = {gm['n_exposed']}) versus "
                  f"{pct(gm['rate_ref'])} on other monsoon days (n = {gm['n_ref']}, p = {gm['fisher_p']:.2g})")
    s2 += '.'
    if adj_sig and out['or_city_month'] > 1:
        s3 = (f"If that season-adjusted association were causal, heavy-rain days would account for about {out['attrib_cancels_adj']:.0f} cancellations "
              f"(range {out['attrib_cancels_lo']:.0f} to {out['attrib_cancels_hi']:.0f}), or {out['attrib_pp_adj']:.2f}pp of the platform-wide cancellation rate "
              f"(range {out['attrib_pp_lo']:.2f} to {out['attrib_pp_hi']:.2f}pp).")
    else:
        s3 = (f"The season-adjusted estimate of cancellations attributable to heavy-rain days is {out['attrib_cancels_adj']:.0f} (range {out['attrib_cancels_lo']:.0f} to "
              f"{out['attrib_cancels_hi']:.0f}), i.e. {out['attrib_pp_adj']:+.2f}pp of the platform rate (range {out['attrib_pp_lo']:+.2f} to {out['attrib_pp_hi']:+.2f}pp), "
              f"so rain on the check-in day cannot be shown to move cancellations in this sample.")
    s4 = "Caveat: ERA5 is a ~25 km grid average for the check-in date, not what the guest saw when cancelling, so this shows association only."
    return tag + ' '.join([s1, s2, s3, s4])


# =========================================================================== fake API (for offline testing only)
class _FakeResponse:
    def __init__(self, payload): self._p, self.status_code, self.text = payload, 200, json.dumps(payload)[:100]
    def json(self): return self._p


class MockSession:
    """Fake HTTP layer. The payload goes through the SAME parsing/validation code as a real response."""
    def get(self, url, params=None, timeout=None):
        city = 'Goa' if abs(params['latitude'] - 15.49) < 1 else 'Manali'
        rng = np.random.default_rng(7 if city == 'Goa' else 11)
        days = pd.date_range(params['start_date'], params['end_date']); m = days.month.values
        if city == 'Goa':
            wet = np.isin(m, [6, 7, 8, 9]); p = np.where(rng.random(len(days)) < np.where(wet, .8, .02), rng.gamma(1.2, 30, len(days)), 0)
            t = 32 + 2 * np.sin((m - 3) / 12 * 2 * np.pi) - 3 * wet + rng.normal(0, 1, len(days))
        else:
            wet = np.isin(m, [7, 8]); p = np.where(rng.random(len(days)) < np.where(wet, .6, .12), rng.gamma(1.5, 9, len(days)), 0)
            t = 18 + 10 * np.sin((m - 4) / 12 * 2 * np.pi) + rng.normal(0, 2, len(days))
        return _FakeResponse({'daily': {'time': [d.strftime('%Y-%m-%d') for d in days], 'precipitation_sum': np.round(p, 1).tolist(),
                                        'temperature_2m_max': np.round(t, 1).tolist()}})


# =========================================================================== main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--csv', default=os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')); ap.add_argument('--out', default=None)
    ap.add_argument('--cache', default=os.path.join(ROOT, 'data', 'external', 'era5'))
    ap.add_argument('--refresh', action='store_true', help='ignore cached API responses')
    ap.add_argument('--offline', action='store_true', help='never call the API; use the cache only')
    ap.add_argument('--mock', action='store_true', help='FAKE weather for testing the pipeline; results are not real')
    a = ap.parse_args(argv)
    out_dir = a.out or os.path.join(ROOT, 'results', 'weather_MOCK_TEST' if a.mock else 'weather'); os.makedirs(out_dir, exist_ok=True)
    cache = os.path.join(out_dir, 'mock_cache') if a.mock else a.cache
    if a.mock: a.refresh = True                                   # a mock run never reuses an old mock cache
    if a.mock: print('*' * 78 + '\n*** MOCK MODE: weather is SYNTHETIC. Use it only to test the code. Never quote these results. ***\n' + '*' * 78)

    b, n_platform = load_bookings(a.csv)
    session = MockSession() if a.mock else make_session()
    print('\nFetching weather (one request per city):')
    frames = [get_city_weather(session, c, lat, lon, cache, a.refresh, a.offline) for c, (lat, lon) in CITIES.items()]
    frames = [f for f in frames if f is not None]
    if not frames:
        print('\nNo weather data could be loaded for any city, so nothing can be analysed. Re-run with internet access (or restore data/external/era5).'); return 2
    w = pd.concat(frames, ignore_index=True)
    m = merge_weather(b, w)
    missing = m.precip_mm.isna().sum()
    print(f'\nMerge: {len(m)} bookings, {len(m) - missing} with weather, {missing} without (dropped from the tests).')
    m, thr = add_flags(m, w)
    print('Thresholds (from each city\'s full-year 2024 series):'); [print(f'  {c}: heavy rain >= {v["rain"]:.1f} mm | hot tmax >= {v["hot"]:.1f} C | cold tmax <= {v["cold"]:.1f} C') for c, v in thr.items()]
    res, out, dr, d = analyse(m, thr, n_platform)
    pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
    show = res.copy(); show[['rate_exposed', 'rate_ref']] = (show[['rate_exposed', 'rate_ref']] * 100).round(1)
    print('\nRESULTS (rates in %, differences in percentage points):'); print(show.round(3).drop(columns=['k_exposed', 'k_ref']).to_string(index=False))
    print('\nDose-response by IMD daily rain class:'); print(dr.round(3).to_string(index=False))
    print('\nModel summary:', {k: (round(v, 3) if isinstance(v, float) else v) for k, v in out.items() if k != 'goa_monsoon'})
    if out.get('goa_monsoon'): print('Goa Jun-Aug within-season:', {k: (round(v, 3) if isinstance(v, float) else v) for k, v in out['goa_monsoon'].items()})
    ms = [(k, float(v)) for k, v in out.items() if isinstance(v, (int, float))]
    ms += [('goa_jja_' + k, float(v)) for k, v in (out.get('goa_monsoon') or {}).items() if isinstance(v, (int, float))]
    pd.DataFrame(ms, columns=['metric', 'value']).round(4).to_csv(os.path.join(out_dir, 'model_summary.csv'), index=False)   # every number quoted in WEATHER_INSIGHT.md can be checked in results/weather/
    cr = cluster_robustness(d)
    print('\nCluster-robust check (the check-in day is the unit of resampling):'); print(cr.round(3).to_string(index=False))
    cr.round(4).to_csv(os.path.join(out_dir, 'cluster_robustness.csv'), index=False)
    insight = draft_insight(res, out, thr, a.mock)
    print('\nINSIGHT DRAFT:\n' + insight)
    m.to_csv(os.path.join(out_dir, 'bookings_with_weather.csv'), index=False); w.to_csv(os.path.join(out_dir, 'weather_daily.csv'), index=False)
    res.to_csv(os.path.join(out_dir, 'results.csv'), index=False); dr.to_csv(os.path.join(out_dir, 'dose_response.csv'), index=False)
    with open(os.path.join(out_dir, 'insight_draft.md'), 'w', encoding='utf-8') as f: f.write(insight + '\n')
    make_figure(d, w, os.path.join(out_dir, 'fig01_weather-vs-cancellations.png'), a.mock)
    print(f'\nSaved to {out_dir}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
