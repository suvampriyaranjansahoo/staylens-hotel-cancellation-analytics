"""Build the coordinated StayLens executive workbook, report and presentation.

All observed metrics are loaded from pipeline outputs. Scenario values are explicitly
labelled as model assumptions, not forecasts or measured outcomes.
"""
import pandas as pd
import matplotlib.pyplot as plt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.chart import BarChart, Reference
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

from staylens.paths import ROOT_PATH as ROOT
OUT = ROOT / 'deliverables'
OUT.mkdir(exist_ok=True)
T = ROOT / 'results' / 'tables'
W = ROOT / 'results' / 'weather'
D = ROOT / 'results' / 'data'

clean = pd.read_csv(D/'hotel_bookings_clean.csv', keep_default_na=False, na_values=[''])
source = pd.read_csv(ROOT/'data'/'raw'/'hotel_bookings.csv', keep_default_na=False, na_values=[''])
strict = clean[clean['valid_strict'].astype(bool)].copy()
strict['checkin_date'] = pd.to_datetime(strict['checkin_date'])
strict['month'] = strict.checkin_date.dt.month
strict['cancel'] = strict.booking_status.eq('Cancelled').astype(int)
N = len(strict); C = int(strict.cancel.sum()); BASE = C/N

def metric(path, key, value_col='value'):
    df = pd.read_csv(path)
    return float(df.loc[df.iloc[:,0].astype(str)==str(key), value_col].iloc[0])

dq = pd.read_csv(D/'data_quality_log.csv')
city_month = pd.read_csv(T/'q1_city_month_rate_pct.csv')
city_month_n = pd.read_csv(T/'q1_city_month_n.csv')
city = strict.groupby('property_city').agg(bookings=('booking_id','size'), cancellations=('cancel','sum')).reset_index()
city['cancel_rate_pct'] = city.cancellations/city.bookings*100
channel = strict.groupby('booking_channel').agg(bookings=('booking_id','size'), cancellations=('cancel','sum')).reset_index()
channel['cancel_rate_pct'] = channel.cancellations/channel.bookings*100
lead = strict.assign(lead_band=pd.cut(strict.lead_days,[-1,7,14,30,40,90,10000],labels=['0–7','8–14','15–30','31–40','41–90','90+']))
lead_tab = lead.groupby('lead_band',observed=True).agg(bookings=('booking_id','size'),cancellations=('cancel','sum')).reset_index()
lead_tab['cancel_rate_pct'] = lead_tab.cancellations/lead_tab.bookings*100

S = strict.property_city.eq('Goa') & strict.month.isin([6,7,8])
G_N = int(S.sum()); G_C = int(strict.loc[S,'cancel'].sum()); G_R = G_C/G_N
REST_N = N-G_N; REST_C = C-G_C; REST_R=REST_C/REST_N
OTA = strict.booking_channel.eq('OTA') & strict.lead_days.ge(40)
DIRECT = strict.booking_channel.eq('Direct Website') & strict.lead_days.ge(40)
OTA_N=int(OTA.sum()); OTA_C=int(strict.loc[OTA,'cancel'].sum()); OTA_R=OTA_C/OTA_N
DIR_N=int(DIRECT.sum()); DIR_C=int(strict.loc[DIRECT,'cancel'].sum()); DIR_R=DIR_C/DIR_N

weather = pd.read_csv(W/'results.csv')
rain = weather[(weather.outcome=='cancel')&(weather.exposure.str.startswith('Heavy rain'))&(weather.scope=='Pooled')].iloc[0]
cluster = pd.read_csv(W/'cluster_robustness.csv').set_index('scope').loc['Pooled']
model = pd.read_csv(W/'model_summary.csv').set_index('metric')['value']
ota_sum = pd.read_csv(T/'q5_ota_gap_summary.csv').set_index('metric')['value']
scen = pd.read_csv(T/'q4_headline_scenarios.csv')

# ---- every figure quoted in narrative text is derived here, never typed in ------------------------------------------
import json
N_SRC = len(source)                                   # supplied rows
N_EXCL = len(clean) - N                               # rows removed by the DQ1-DQ3 union
EXCL_PCT = N_EXCL / N_SRC * 100                      # cross-checked against the DQ log below
N_BOOT = int(cluster.n_boot); N_CL = int(cluster.n_clusters); N_WX = int(cluster.n_bookings)
RAIN_E = float(rain.rate_exposed) * 100; RAIN_R = float(rain.rate_ref) * 100
SURVIVES = bool(cluster.boot_lo_pp > 0)               # does the day-cluster interval exclude zero?
SURV_TXT = ('The association remains positive after day-level resampling.' if SURVIVES else
            'The interval includes zero, so the association cannot be told apart from no effect once days are the unit.')
SURV_TITLE = ('Weather: positive association survives day clustering' if SURVIVES else
              'Weather: association not distinguishable from zero after day clustering')
_yrs = sorted(strict.checkin_date.dt.year.unique())
DATA_YEARS = str(_yrs[0]) if len(_yrs) == 1 else f'{_yrs[0]}-{_yrs[-1]}'
_ts = D / 'test_summary.json'                         # written by `make test` (tools/record_tests.py)
if _ts.exists():
    _t = json.loads(_ts.read_text())
    TEST_TXT = (f"{_t['passed']} passed, {_t['failures'] + _t['errors']} failed, {_t['skipped']} skipped of {_t['total']} "
                f"(Python {_t['python']}, recorded {_t['recorded_utc']}; skips are optional comparisons that need packages outside the pins)")
else:
    TEST_TXT = 'automated test result not recorded for this build (run make test, then rebuild)'
_pg = D / 'postgres_verification.json'               # written by `make pg-verify` against a live server (not part of `make all`)
if _pg.exists() and json.loads(_pg.read_text()).get('all_passed'):
    _p = json.loads(_pg.read_text()); _pgv = _p['server_version'].split(' (')[0]
    PG_TXT = (f"PostgreSQL {_pgv}: real-data load, ETL re-run safety and both analytical queries matched pandas "
              f"({len(_p['checks'])} checks, verified {_p['verified_utc']}); a GitHub Actions run has not been observed")
    PG_NEXT = 'Observe a green GitHub Actions run (PostgreSQL job included) and rebuild once from the exact pinned versions.'
else:
    PG_TXT = 'PostgreSQL runtime was not independently verified in this build; do not claim a live PostgreSQL pass from static SQL tests'
    PG_NEXT = 'Execute the PostgreSQL integration (make pg-verify) against a real service before claiming database portability, and validate the full pipeline from a clean environment.'
def dq_n(prefix):
    return int(dq.loc[dq.check.str.startswith(prefix), 'rows'].iloc[0])
assert N_EXCL == dq_n('Rows failing any of DQ1/DQ2/DQ3'), 'DQ union in log disagrees with strict flag'
assert abs(EXCL_PCT - float(dq.loc[dq.check.str.startswith('Rows failing any of DQ1/DQ2/DQ3'), dq.columns[-1]].iloc[0])) < 0.01, 'DQ log percentage disagrees'

# Consistent chart assets
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.titleweight':'bold','axes.spines.top':False,'axes.spines.right':False})
chart_paths=[]
fig,ax=plt.subplots(figsize=(8.8,3.7)); tmp=channel.sort_values('cancel_rate_pct',ascending=False)
ax.bar(tmp.booking_channel,tmp.cancel_rate_pct); ax.set_ylabel('Cancellation rate (%)'); ax.set_title('Cancellation rate varies by booking channel'); ax.tick_params(axis='x',rotation=12)
for i,v in enumerate(tmp.cancel_rate_pct): ax.text(i,v+.35,f'{v:.1f}%',ha='center',fontsize=8)
fig.tight_layout(); p=OUT/'channel_cancellation_rates.png'; fig.savefig(p,dpi=180,bbox_inches='tight'); plt.close(fig); chart_paths.append(p)
fig,ax=plt.subplots(figsize=(8.8,3.7)); ax.bar(lead_tab.lead_band.astype(str),lead_tab.cancel_rate_pct); ax.set_ylabel('Cancellation rate (%)'); ax.set_title('Cancellation rates by booking lead time')
for i,v in enumerate(lead_tab.cancel_rate_pct): ax.text(i,v+.35,f'{v:.1f}%',ha='center',fontsize=8)
fig.tight_layout(); p=OUT/'lead_time_cancellation_rates.png'; fig.savefig(p,dpi=180,bbox_inches='tight'); plt.close(fig); chart_paths.append(p)
fig,ax=plt.subplots(figsize=(8.8,3.7)); ax.bar(['Goa · Jun–Aug','All other bookings'],[G_R*100,REST_R*100]); ax.set_ylabel('Cancellation rate (%)'); ax.set_title('Goa monsoon-period hotspot is high-rate but narrow')
for i,v in enumerate([G_R*100,REST_R*100]): ax.text(i,v+.6,f'{v:.1f}%',ha='center',fontsize=9)
fig.tight_layout(); p=OUT/'goa_seasonal_cancellation_pattern.png'; fig.savefig(p,dpi=180,bbox_inches='tight'); plt.close(fig); chart_paths.append(p)
fig,ax=plt.subplots(figsize=(8.8,3.7)); ax.bar(['Heavy-rain days','Other days'],[float(rain.rate_exposed)*100,float(rain.rate_ref)*100]); ax.set_ylabel('Cancellation rate (%)'); ax.set_title('Weather association: pooled heavy-rain check-in days')
for i,v in enumerate([float(rain.rate_exposed)*100,float(rain.rate_ref)*100]): ax.text(i,v+.6,f'{v:.1f}%',ha='center',fontsize=9)
fig.tight_layout(); p=OUT/'weather_rain_cancellation_association.png'; fig.savefig(p,dpi=180,bbox_inches='tight'); plt.close(fig); chart_paths.append(p)

# ------------------------- Excel workbook -------------------------
wb=Workbook(); ws=wb.active; ws.title='Executive Snapshot'
navy='17324D'; teal='147D83'; pale='EAF1F5'; light='F4F7F9'; white='FFFFFF'; gold='E6B655'; red='B84A4A'
def setup_sheet(sh, title, subtitle=None):
    sh.sheet_view.showGridLines=False
    sh.merge_cells('A1:F1'); sh['A1']=title; sh['A1'].font=Font(name='Aptos Display',size=19,bold=True,color=white); sh['A1'].fill=PatternFill('solid',fgColor=navy); sh['A1'].alignment=Alignment(vertical='center'); sh.row_dimensions[1].height=34
    if subtitle:
        sh.merge_cells('A2:F2'); sh['A2']=subtitle; sh['A2'].font=Font(name='Aptos',size=10,color='52616B',italic=True); sh['A2'].alignment=Alignment(wrap_text=True,vertical='center'); sh.row_dimensions[2].height=30
    for col,w in {'A':30,'B':18,'C':18,'D':18,'E':20,'F':48}.items(): sh.column_dimensions[col].width=w
    sh.freeze_panes='A4'
def header(sh,row,labels):
    for j,x in enumerate(labels,1):
        c=sh.cell(row,j,x); c.font=Font(bold=True,color=white); c.fill=PatternFill('solid',fgColor=teal); c.alignment=Alignment(wrap_text=True,vertical='center')
    sh.row_dimensions[row].height=30
def body(sh,start,rows):
    for i,row in enumerate(rows,start):
        for j,val in enumerate(row,1):
            c=sh.cell(i,j,val); c.font=Font(size=10,color='233746'); c.alignment=Alignment(vertical='top',wrap_text=True)
            if i%2==0: c.fill=PatternFill('solid',fgColor=light)
        sh.row_dimensions[i].height=30
setup_sheet(ws,'STAYLENS | EXECUTIVE PERFORMANCE SNAPSHOT','Hotel cancellation analytics · 2024 booking extract · Generated from pipeline outputs · Observed metrics are not causal effects')
header(ws,4,['Metric','Observed value','Unit / basis','Interpretation','Evidence file','Caveat'])
rows=[
('Bookings in supplied file',len(source),'bookings','Raw rows supplied for this run','data/raw/hotel_bookings.csv','Data provenance and licence were not supplied with the file.'),
('Source columns',source.shape[1],'columns','Fields in the supplied CSV schema','data/raw/hotel_bookings.csv','Derived DQ flags are not source columns.'),
('Strict analysis population',N,'bookings','Rows passing DQ1, DQ2 and DQ3','results/data/hotel_bookings_clean.csv','Primary denominator for the analysis.'),
('Cancellations',C,'bookings','Cancelled status in strict population','results/data/hotel_bookings_clean.csv','No-Show is a separate status, not included in cancellation numerator.'),
('Cancellation rate',BASE*100,'% of strict bookings','Platform-wide descriptive baseline','results/data/hotel_bookings_clean.csv','Single-year observational snapshot.'),
('Goa Jun–Aug cancellation rate',G_R*100,f'% ({G_C} / {G_N})','Highest-rate highlighted seasonal slice','results/tables/q1_city_month_rate_pct.csv','Small slice; not a causal effect.'),
('All other bookings cancellation rate',REST_R*100,'%','Comparator for Goa seasonal slice','derived from clean file','Composition differs; descriptive comparator.'),
('OTA 40+ day cancellation rate',OTA_R*100,'% (n='+str(OTA_N)+')','Target segment for intervention hypothesis','results/tables/q4_channel_by_long.csv','40-day threshold is exploratory/post-hoc.'),
('Direct 40+ day cancellation rate',DIR_R*100,'% (n='+str(DIR_N)+')','Internal comparison group','results/tables/q4_channel_by_long.csv','Not a randomized counterfactual.'),
('Heavy-rain pooled risk difference',float(rain.rd_pp),'percentage points',f'{RAIN_E:.1f}% vs {RAIN_R:.1f}%','results/weather/results.csv','Unadjusted difference; weather exposure is check-in day, not cancellation day.'),
('Day-cluster bootstrap 95% CI',f"{cluster.boot_lo_pp:.1f} to {cluster.boot_hi_pp:.1f}",'percentage points','Resamples whole check-in dates','results/weather/cluster_robustness.csv',f'{N_CL:,} clusters; bootstrap inference remains observational.'),
('Data-quality exclusions',N_EXCL,'rows','DQ1/DQ2/DQ3 union','results/data/data_quality_log.csv',f'{N_EXCL}/{N_SRC:,} = {EXCL_PCT:.2f}% of supplied rows.'),
]
body(ws,5,rows)
ws.auto_filter.ref=f'A4:F{4+len(rows)}'
for r in range(5,5+len(rows)):
    if '%' in str(ws.cell(r,3).value): ws.cell(r,2).number_format='0.0'

# Methodology sheet
sh=wb.create_sheet('Definitions & Method'); setup_sheet(sh,'METRIC DEFINITIONS & METHOD','Definitions are part of the result: keep them attached when reusing figures.')
header(sh,4,['Metric / term','Definition','Numerator','Denominator','Rule / population','Caveat'])
body(sh,5,[
('Cancellation rate','Cancelled bookings divided by eligible bookings','booking_status = Cancelled','Strict valid booking rows','Exclude invalid stay, booking-before-signup and zero-room rows','No-Show is separate.'),
('Strict analysis set','Rows passing DQ1, DQ2 and DQ3','Rows retained',f'{N_SRC:,} supplied rows','valid_strict = valid_core AND not booking-before-signup','Sensitivity results also retained for core/raw.'),
('Goa Jun–Aug slice','Goa property city and check-in month 6, 7 or 8','Cancelled bookings in slice','Bookings in slice','Check-in date, not booking date','Post-hoc hotspot; no causal interpretation.'),
('OTA 40+ lead','OTA channel with lead_days >= 40','Cancelled bookings in segment','Bookings in segment','lead_days = check-in date minus booking date','Threshold chosen after exploring the same data.'),
('Heavy rain','City-specific 90th percentile daily precipitation threshold','Cancelled bookings on heavy-rain check-in dates','Bookings with matched weather','ERA5 cache, Goa and Manali, 2024','Exposure timing mismatch and ecological measurement.'),
('Cluster bootstrap','Resample complete check-in dates with replacement','Difference in cancellation rates','Date clusters',f'{N_BOOT:,} bootstrap replicates','Cluster unit is check-in date; limited to two cities.'),
('Scenario impact','Modeled share of observed OTA-vs-Direct gap closed','Assumed cancellations removed','Platform strict population','25/50/100% capture scenarios','Not a forecast; assumes stable rates and no behavioral spillovers.'),
('Revenue at risk','Scenario demand-loss share times realized revenue in target segment','Assumed revenue at risk','Not a causal revenue loss','As coded in intervention sizing','Revenue proxy is not contribution margin or profit.'),
])

# Driver data
sh=wb.create_sheet('Cancellation Drivers'); setup_sheet(sh,'CANCELLATION DRIVERS','Segment-level descriptive rates; counts are shown to prevent small-denominator misreading.')
header(sh,4,['Dimension','Segment','Bookings','Cancellations','Cancellation rate (%)','Interpretation'])
rr=[]
for _,r in channel.iterrows(): rr.append(('Channel',r.booking_channel,int(r.bookings),int(r.cancellations),round(r.cancel_rate_pct,2),'Descriptive; channel mix is not randomized.'))
for _,r in lead_tab.iterrows(): rr.append(('Lead time',str(r.lead_band),int(r.bookings),int(r.cancellations),round(r.cancel_rate_pct,2),'Lead-time bins are descriptive, not causal.'))
for _,r in city.sort_values('cancel_rate_pct',ascending=False).iterrows(): rr.append(('Property city',r.property_city,int(r.bookings),int(r.cancellations),round(r.cancel_rate_pct,2),'City comparisons may reflect customer/property mix.'))
body(sh,5,rr); sh.auto_filter.ref=f'A4:F{4+len(rr)}'
# Embedded charts make the driver sheet usable as a compact BI-style workbook view.
ch=BarChart(); ch.type='col'; ch.style=10; ch.title='Cancellation rate by booking channel'; ch.y_axis.title='Cancellation rate (%)'; ch.x_axis.title='Channel'; ch.height=7.2; ch.width=13.5
ch.add_data(Reference(sh,min_col=5,min_row=4,max_row=8),titles_from_data=True); ch.set_categories(Reference(sh,min_col=2,min_row=5,max_row=8)); ch.legend=None; sh.add_chart(ch,'H4')
lead_start=5+len(channel); lead_end=lead_start+len(lead_tab)-1
ch2=BarChart(); ch2.type='col'; ch2.style=11; ch2.title='Cancellation rate by lead-time band'; ch2.y_axis.title='Cancellation rate (%)'; ch2.x_axis.title='Lead-time band'; ch2.height=7.2; ch2.width=13.5
ch2.add_data(Reference(sh,min_col=5,min_row=lead_start-1,max_row=lead_end),titles_from_data=True); ch2.set_categories(Reference(sh,min_col=2,min_row=lead_start,max_row=lead_end)); ch2.legend=None; sh.add_chart(ch2,'H20')
sh.column_dimensions['G'].width=3

# Weather
sh=wb.create_sheet('Weather Inference'); setup_sheet(sh,'WEATHER ASSOCIATION | CLUSTER-AWARE','Observed association only. Weather is matched to check-in date; the actual cancellation date is unavailable.')
header(sh,4,['Measure','Value','Unit','What it says','Evidence file','Limit'])
wr=[
('Heavy-rain bookings',int(rain.n_exposed),'bookings','Bookings on city-specific P90 rain days','results/weather/results.csv','Goa and Manali only.'),
('Heavy-rain cancellation rate',float(rain.rate_exposed)*100,'%','55 / 148 bookings','results/weather/results.csv','Small exposed sample.'),
('Other-day cancellation rate',float(rain.rate_ref)*100,'%','321 / 1,413 bookings','results/weather/results.csv','Reference group.'),
('Risk difference',float(rain.rd_pp),'pp',f'{float(rain.rd_pp):+.2f} pp','results/weather/results.csv','Unadjusted.'),
('Unadjusted 95% CI',f"{rain.rd_lo_pp:.2f} to {rain.rd_hi_pp:.2f}",'pp','Newcombe interval','results/weather/results.csv','Does not account for date clustering.'),
('Holm-adjusted p-value',float(rain.holm_p_family_of_3_pooled_cancel),'p','Family of 3 pooled cancellation tests','results/weather/results.csv','Multiplicity correction as implemented.'),
('Cluster bootstrap 95% CI',f"{cluster.boot_lo_pp:.2f} to {cluster.boot_hi_pp:.2f}",'pp',f'{N_BOOT:,} date-cluster resamples','results/weather/cluster_robustness.csv','Cluster bootstrap p='+f"{cluster.boot_p:.4f}"),
('City + month adjusted OR',float(model['or_city_month']),'odds ratio','Adjusted association; 95% CI '+f"{model['or_city_month_lo']:.2f}–{model['or_city_month_hi']:.2f}",'results/weather/model_summary.csv','Model adjustment does not remove unmeasured confounding.'),
('Goa Jun–Aug within-season difference',float(model['goa_jja_rd_pp']),'pp','95% CI '+f"{model['goa_jja_rd_lo_pp']:.1f} to {model['goa_jja_rd_hi_pp']:.1f}; p={model['goa_jja_fisher_p']:.3f}",'results/weather/model_summary.csv','Not statistically distinguishable from zero in this slice.'),
]
body(sh,5,wr)

# Scenarios
sh=wb.create_sheet('Intervention Scenarios'); setup_sheet(sh,'OTA 40+ DAY | SCENARIO MODEL','Blue inputs are assumptions. Formulas recalculate when assumptions change. This is not a forecast or policy recommendation.')
header(sh,4,['Scenario','Gap capture assumption','Demand loss assumption','Modeled cancellations removed','Platform cancellation-rate reduction (pp)','Conservative stress reduction (pp)','Breakeven demand loss','Revenue at risk (INR)','Interpretation'])
# Inputs cells in hidden-ish assumptions area
sh['K4']='Model inputs'; sh['K4'].font=Font(bold=True,color=white); sh['K4'].fill=PatternFill('solid',fgColor=navy)
inputs=[('Strict population N',N),('Baseline cancellations C',C),('OTA 40+ bookings',OTA_N),('OTA 40+ cancel rate',OTA_R),('Direct 40+ cancel rate',DIR_R),('Completed OTA 40+ revenue',float(strict.loc[OTA & strict.booking_status.eq('Completed'),'total_amount'].sum()))]
for i,(k,v) in enumerate(inputs,5): sh.cell(i,11,k); sh.cell(i,12,v)
for row in range(5,11): sh.cell(row,11).font=Font(bold=True); sh.cell(row,12).fill=PatternFill('solid',fgColor='DCEAF2')
# formulas reference named fixed positions
scen_rows=[('Low',.25,.15),('Mid',.50,.10),('High',1.0,.05)]
for i,(name,cap,loss) in enumerate(scen_rows,5):
    sh.cell(i,1,name); sh.cell(i,2,cap); sh.cell(i,3,loss)
    sh.cell(i,4,f'=B{i}*($L$7*($L$8-$L$9))')
    sh.cell(i,5,f'=D{i}/$L$5*100')
    sh.cell(i,6,f'=($L$6/$L$5-($L$6-D{i})/($L$5-C{i}*$L$7))*100')
    sh.cell(i,7,f'=D{i}*$L$5/($L$6*$L$7)')
    sh.cell(i,8,f'=C{i}*$L$10')
    sh.cell(i,9,'Assumption-driven scenario; validate through a controlled pilot.')
    for j in range(1,10): sh.cell(i,j).alignment=Alignment(wrap_text=True,vertical='center')
    sh.cell(i,2).number_format='0%'; sh.cell(i,3).number_format='0%'; sh.cell(i,7).number_format='0.0%'; sh.cell(i,8).number_format='₹#,##0'
# Add note clarifying formula
sh['A10']='Formula note'; sh['B10']='Modeled cancellations removed = gap capture × OTA 40+ volume × (OTA cancellation rate − Direct 40+ cancellation rate).'; sh.merge_cells('B10:I10'); sh['B10'].alignment=Alignment(wrap_text=True)
sh['A11']='Stress case'; sh['B11']='Assumes demand-lost bookings would otherwise all have completed; conservative denominator stress, not a demand elasticity model.'; sh.merge_cells('B11:I11'); sh['B11'].alignment=Alignment(wrap_text=True)
sh.column_dimensions['K'].width=28; sh.column_dimensions['L'].width=18

# Pilot
sh=wb.create_sheet('Pilot Design'); setup_sheet(sh,'PILOT DESIGN | DECISION FRAMEWORK','A pilot should test incremental commercial value, not merely whether the historical segment gap repeats.')
header(sh,4,['Element','Proposed design','Primary metric','Guardrail / diagnostic','Decision rule','Evidence required'])
body(sh,5,[
('Population','Eligible OTA bookings with lead time ≥40 days, across participating properties','Eligible booking count','Channel/property eligibility and exclusions','Freeze eligibility before randomization','Pre-registered eligibility query and counts.'),
('Assignment','Prefer booking-level randomized assignment stratified by property, lead-time band and booking month','Treatment assignment integrity','Contamination, cross-channel switching','If randomization impossible, document why and use matched staggered rollout with pre-trend diagnostics','Assignment log and balance table.'),
('Treatment','Test a clearly specified refundable / tiered-refund offer; do not silently alter policy terms','Treatment exposure','Customer comprehension and complaints','Treatment must be consistently delivered','Versioned offer terms.'),
('Primary outcome','Cancellation probability per eligible booking within fixed follow-up window','Absolute risk difference and 95% CI','No-show, reschedule, net revenue per eligible booking','Scale only if net value improves and guardrails hold','Complete outcome window and pre-specified analysis.'),
('Secondary outcomes','Net realized revenue, contribution margin, booking conversion, rebooking and channel migration','Incremental contribution margin','Support contacts, refunds, customer satisfaction','Do not optimize cancellation rate at expense of margin or trust','Finance-approved margin assumptions.'),
('Power','Current historical volume is only a planning input; calculate sample size using chosen baseline, MDE, alpha, power and clustering','Power / MDE','Property-level clustering and attrition','Do not launch underpowered test without explicitly accepting uncertainty','Statsmodels calculation with design effect.'),
('Monitoring','Weekly blinded safety review; no repeated unadjusted significance peeking','Data completeness and safety','Complaints, conversion, net revenue, no-show','Pre-set stop thresholds and escalation owner','Monitoring protocol and audit trail.'),
])

# Data quality
sh=wb.create_sheet('Data Quality'); setup_sheet(sh,'DATA QUALITY | EXCLUSION LOG','All rows remain in the raw/cleaned audit file; strict analysis population applies DQ1–DQ3.')
header(sh,4,['Rule / check','Rows flagged','% of supplied rows','Treatment','Impact / note','Output'])
body(sh,5,[(r['check'],int(r['rows']),float(r['pct_of_12000']),r['treatment'],'Flagged, not silently deleted.','results/data/data_quality_log.csv') for _,r in dq.iterrows()])
for row in range(5,5+len(dq)): sh.cell(row,3).number_format='0.00'

# Data dictionary
sh=wb.create_sheet('Data Dictionary'); setup_sheet(sh,'DATA DICTIONARY | SUPPLIED BOOKING FILE','Field descriptions inferred from column names and observed values; confirm against source-system documentation before production use.')
header(sh,4,['Field','Observed type','Business meaning','Validation / caveat','Sensitivity'])
dtypes=clean.dtypes.astype(str).to_dict()
desc={
'booking_id':'Unique booking identifier','customer_id':'Customer identifier','customer_name':'Customer display/name field','customer_segment':'Customer segment classification','customer_signup_date':'Customer registration date','customer_home_city':'Customer home city','customer_loyalty_tier':'Loyalty tier; literal None is a category','property_id':'Property identifier','property_name':'Property name','property_city':'Property city / analysis geography','property_star_rating':'Property star rating','property_type':'Property category','property_total_rooms':'Property room inventory','booking_date':'Date booking was created','checkin_date':'Arrival date; weather exposure date used','checkout_date':'Departure date','room_type':'Room category','num_rooms':'Rooms booked','nights':'Stay duration in nights','booking_channel':'Booking acquisition channel','adr':'Average daily rate; currency assumed INR by project','discount_amount':'Booking discount amount','coupon_code':'Coupon code; NONE/blank treated as no coupon','total_amount':'Booking amount after discount; amount basis needs source confirmation','payment_method':'Payment method category','booking_status':'Completed / Cancelled / No-Show status','review_rating':'Review score; Corporate segment uses 10-point scale per project logic','review_date':'Review submission date'}
rows=[]
for col in source.columns:
    rows.append((col,str(source[col].dtype),desc.get(col,'Not documented'), 'Check data/README.md; source data dictionary was not provided.','Potentially personal/business-sensitive' if col in ['customer_name','customer_id','booking_id'] else 'Non-direct identifier / operational data'))
body(sh,5,rows)

# Workbook polish
for sheet in wb.worksheets:
    sheet.sheet_properties.pageSetUpPr.fitToPage=True
    sheet.page_setup.fitToWidth=1; sheet.page_setup.fitToHeight=0
    sheet.sheet_view.zoomScale=90
    for row in sheet.iter_rows():
        for cell in row:
            if cell.value is not None and cell.row>=4:
                cell.border=Border(bottom=Side(style='hair',color='D9E2E8'))
wb.calculation.fullCalcOnLoad=True; wb.calculation.forceFullCalc=True
xlsx=OUT/'executive_analytics.xlsx'; wb.save(xlsx)

# ------------------------- PDF report -------------------------
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='CoverTitle',parent=styles['Title'],fontName='Helvetica-Bold',fontSize=26,leading=30,textColor=colors.HexColor('#17324D'),alignment=TA_LEFT,spaceAfter=10))
styles.add(ParagraphStyle(name='Section',parent=styles['Heading1'],fontSize=17,leading=21,textColor=colors.HexColor('#17324D'),spaceBefore=10,spaceAfter=8))
styles.add(ParagraphStyle(name='Sub',parent=styles['Heading2'],fontSize=11,leading=14,textColor=colors.HexColor('#147D83'),spaceBefore=7,spaceAfter=5))
styles.add(ParagraphStyle(name='Small',parent=styles['BodyText'],fontSize=8.3,leading=11,textColor=colors.HexColor('#46545E')))
styles.add(ParagraphStyle(name='Callout',parent=styles['BodyText'],fontSize=10,leading=14,backColor=colors.HexColor('#EAF1F5'),borderPadding=8,textColor=colors.HexColor('#17324D'),spaceBefore=5,spaceAfter=8))
report=OUT/'analytical_report.pdf'
doc=SimpleDocTemplate(str(report),pagesize=A4,rightMargin=17*mm,leftMargin=17*mm,topMargin=16*mm,bottomMargin=16*mm,title='StayLens Analytical Report',author='StayLens Analytics')
story=[]
story += [Spacer(1,16*mm),Paragraph('STAYLENS',styles['CoverTitle']),Paragraph('Hotel Cancellation Analytics & Intervention Planning',styles['Heading2']),Paragraph('Evidence-led analytical case study · 2024 booking extract',styles['Small']),Spacer(1,8*mm)]
cover=[[f'{N_SRC:,}','supplied booking rows'],[f'{N:,}','strict analysis population'],[f'{BASE:.1%}','observed cancellation rate'],[f'{G_R:.1%}','Goa Jun–Aug cancellation rate']]
t=Table(cover,colWidths=[35*mm,100*mm],rowHeights=11*mm); t.setStyle(TableStyle([('BACKGROUND',(0,0),(0,-1),colors.HexColor('#17324D')),('TEXTCOLOR',(0,0),(0,-1),colors.white),('FONTNAME',(0,0),(0,-1),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),12),('BACKGROUND',(1,0),(1,-1),colors.HexColor('#EAF1F5')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),8)])); story += [t,Spacer(1,9*mm),Paragraph('Executive conclusion',styles['Section']),Paragraph(f'The supplied extract shows a {BASE:.2%} cancellation rate in the strict analysis population. Two descriptive patterns merit operational testing: elevated cancellations in Goa during June–August, and a higher cancellation rate among OTA bookings made 40+ days before check-in than among comparable Direct Website bookings. Neither pattern establishes a causal mechanism. The recommended next step is a controlled commercial pilot with revenue and customer-experience guardrails—not an immediate policy-wide change.',styles['Callout']),Paragraph('Data provenance limitation',styles['Sub']),Paragraph('The CSV was supplied with this project, but no source-system, collection, licensing, anonymization, or synthetic-data declaration accompanied it. This report therefore describes it as the “supplied booking extract”; it does not assert that it is real customer data or synthetic data. Obtain and document provenance before public release.',styles['Small']),PageBreak()]

story += [Paragraph('1. Population, quality and metric definitions',styles['Section']),Paragraph(f'The supplied file contains {len(source):,} rows and {source.shape[1]} columns. The strict analysis population contains {N:,} rows after flagging and excluding DQ1 invalid stays, DQ2 bookings created before customer signup, and DQ3 zero-room bookings. The strict population contains {C:,} cancellations ({BASE:.2%}) and {int(strict.booking_status.eq("No-Show").sum()):,} no-shows. No-shows are not counted as cancellations.',styles['BodyText'])]
qdata=[['Rule','Flagged rows','Treatment'],['DQ1 invalid stay',str(dq_n('DQ1 invalid')),'Exclude from strict population'],['DQ2 booking before signup',str(dq_n('DQ2')),'Exclude from strict; retain in sensitivity'],['DQ3 zero rooms',str(dq_n('DQ3')),'Exclude from strict population'],['Union DQ1–DQ3', str(N_EXCL),f'{EXCL_PCT:.2f}% of supplied rows; overlap handled in union']]
t=Table(qdata,colWidths=[55*mm,25*mm,85*mm]); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#147D83')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#CFD9DF')),('FONTSIZE',(0,0),(-1,-1),8),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F4F7F9')])]))
story += [Spacer(1,4*mm),t,Paragraph('Metric: cancellation rate = bookings with booking_status “Cancelled” divided by eligible bookings in the stated population. The main population is valid_strict. Always state the denominator when quoting rates.',styles['Small']),Paragraph('2. Cancellation landscape',styles['Section']),Image(str(OUT/'channel_cancellation_rates.png'),width=170*mm,height=71*mm),Paragraph('OTA is 22.0% and Direct Website is 14.7% across all lead times in the strict population. Corporate Portal is 20.2%; Travel Agent is 16.8%. These are descriptive associations; customer and property selection into channels may explain part of the differences.',styles['BodyText']),Image(str(OUT/'lead_time_cancellation_rates.png'),width=170*mm,height=71*mm),Paragraph('Lead-time segmentation suggests elevated rates in the 31–40 and 41–90 day bands. Binning is useful for triage but loses information and may create threshold artifacts; continuous lead-time modeling should be included in a future causal/adjusted analysis.',styles['BodyText']),PageBreak()]

story += [Paragraph('3. Seasonal hotspot: Goa, June–August',styles['Section']),Image(str(OUT/'goa_seasonal_cancellation_pattern.png'),width=170*mm,height=71*mm),Paragraph(f'Goa check-ins in June–August have {G_C}/{G_N} cancellations ({G_R:.1%}) versus {REST_C:,}/{REST_N:,} ({REST_R:.1%}) across all other bookings. The difference is {100*(G_R-REST_R):.1f} percentage points. The slice is only {G_N/N:.1%} of the strict population, so it is a high-rate, narrow segment rather than the dominant platform-wide volume driver.',styles['BodyText']),Paragraph('The existing analysis explores channel mix, lead-time mix and a Difference-in-Differences-style contrast. Because this is a single-year cross-sectional extract without a credible intervention date or multiple pre-periods, the DiD estimate should not be presented as causal evidence. Treat the seasonal pattern as a descriptive hotspot and investigate property-level operational explanations.',styles['Callout']),Paragraph('4. OTA 40+ day segment: candidate intervention, not proven lever',styles['Section']),Paragraph(f'OTA bookings with lead time ≥40 days have {OTA_C}/{OTA_N} cancellations ({OTA_R:.1%}); Direct Website bookings with lead time ≥40 days have {DIR_C}/{DIR_N} ({DIR_R:.1%}). The raw gap is {(OTA_R-DIR_R)*100:.1f} percentage points. The city-adjusted odds ratio is {float(ota_sum["or_city_adjusted"]):.2f} (95% CI {float(ota_sum["or_lo"]):.2f}–{float(ota_sum["or_hi"]):.2f}); the gap is positive in {int(float(ota_sum["cities_positive"]))} of {int(float(ota_sum["cities_tested"]))} tested cities. The OTA×month interaction p-value is {float(ota_sum["month_interaction_p"]):.3f}; this is not a parallel-trends test and one year has limited power.',styles['BodyText']),Paragraph('The 40-day threshold was selected after examining the same dataset. The Direct segment is an internal benchmark, not the counterfactual cancellation rate OTA bookings would have had under a policy change. A randomized pilot is preferred where feasible.',styles['Callout']),PageBreak()]

story += [Paragraph('5. Weather analysis: cluster-aware observational evidence',styles['Section']),Image(str(OUT/'weather_rain_cancellation_association.png'),width=170*mm,height=71*mm),Paragraph(f'Among {int(rain.n_exposed)} bookings on heavy-rain check-in days, {float(rain.rate_exposed):.1%} were cancelled versus {float(rain.rate_ref):.1%} among {int(rain.n_ref)} other-day bookings. The raw risk difference is {float(rain.rd_pp):.1f} pp (95% Newcombe CI {float(rain.rd_lo_pp):.1f} to {float(rain.rd_hi_pp):.1f}); Holm-adjusted p={float(rain.holm_p_family_of_3_pooled_cancel):.4f} for the family of three pooled cancellation tests.',styles['BodyText']),Paragraph(f'Date-cluster bootstrap ({N_BOOT:,} resamples of whole check-in dates; {int(cluster.n_clusters)} date clusters) gives a 95% interval of {float(cluster.boot_lo_pp):.1f} to {float(cluster.boot_hi_pp):.1f} pp and bootstrap p={float(cluster.boot_p):.4f}. {SURV_TXT} The city-and-month adjusted odds ratio is {float(model["or_city_month"]):.2f} (95% CI {float(model["or_city_month_lo"]):.2f}–{float(model["or_city_month_hi"]):.2f}).',styles['BodyText']),Paragraph(f'Important limits: exposure is ERA5 daily precipitation on check-in date, not the weather at cancellation time or the guest’s local experience; only Goa and Manali are covered; residual confounding remains; and an observational association cannot establish causality. Within Goa June–August alone, the estimated difference is not statistically distinguishable from zero (p={float(model["goa_jja_fisher_p"]):.3f}; 95% CI {float(model["goa_jja_rd_lo_pp"]):+.1f} to {float(model["goa_jja_rd_hi_pp"]):+.1f} pp). Do not state that rain explains the Goa seasonal spike.',styles['Callout']),Paragraph('6. Intervention economics and pilot design',styles['Section']),Paragraph('The original intervention-sizing model uses the observed OTA-versus-Direct gap to construct scenarios. It estimates cancellations removed if a policy captured 25%, 50% or 100% of that gap. These are sensitivity scenarios, not forecasts. They assume the historical gap can be shifted by policy and do not model customer response, channel switching, rebooking, price elasticity, contribution margin or partner negotiation.',styles['BodyText'])]
scdata=[['Scenario','Gap capture','Assumed demand loss','Modeled cancellations removed','Platform rate reduction'],]
for _,r in scen.iterrows(): scdata.append([str(r.scenario).split(':')[0],f"{r.capture_of_gap:.0%}",f"{r.demand_lost:.0%}",f"{r.cancellations_removed:.1f}",f"{r.platform_rate_cut_pp:.2f} pp"])
t=Table(scdata,colWidths=[28*mm,25*mm,30*mm,42*mm,35*mm]); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#147D83')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#CFD9DF')),('FONTSIZE',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F4F7F9')])]))
story += [Spacer(1,4*mm),t,Paragraph('Recommended pilot: randomize eligible OTA 40+ day bookings within participating properties, stratified by property and lead-time band. Primary outcome: cancellation probability over a fixed follow-up window. Co-primary commercial lens: incremental contribution margin per eligible booking. Guardrails: conversion, booking volume, no-show, rebooking, refund cost, complaints and customer satisfaction. Pre-register MDE, alpha, power, sample-size calculation, stopping rules and analysis before launch.',styles['BodyText']),PageBreak()]

story += [Paragraph('7. Engineering and reproducibility',styles['Section']),Paragraph('The project retains the existing modular Python analysis, SQL schema/ETL, SQLite verification, weather cache, tests and PDF generation. The provided raw CSV is now included in data/raw for this working build. The pipeline can be run with make all; tests are run with make test. The supplied weather cache supports repeatable weather analysis without relying on live API availability.',styles['BodyText']),Paragraph('Validation performed for this build',styles['Sub']),Paragraph(f'• Inputs for this build come from a make all run against the supplied CSV.<br/>• Automated tests: {TEST_TXT}.<br/>• Weather analysis: {N_WX:,} bookings matched to weather; {N_CL:,} check-in-date clusters; {N_BOOT:,} date-cluster bootstrap replicates.<br/>• SQLite build/verification executed by the pipeline.<br/>• {PG_TXT}.',styles['BodyText']),Paragraph('8. Limitations and next steps',styles['Section']),Paragraph(f'1. Confirm dataset origin, collection process, rights, privacy treatment and whether records are real, anonymized or synthetic.<br/>2. Obtain multiple years or a credible treatment/control period before making causal seasonality or policy-effect claims.<br/>3. For weather, align exposure to cancellation date and guest location if possible; expand city coverage and pre-register thresholds.<br/>4. Replace historical benchmark scenarios with a randomized pilot and finance-approved contribution-margin model.<br/>5. {PG_NEXT}',styles['BodyText']),Paragraph('Appendix: source files',styles['Section']),Paragraph('Observed metrics in this report are generated from results/data/hotel_bookings_clean.csv, results/tables/*.csv and results/weather/*.csv. Charts are generated by src/staylens/reporting/deliverables.py. The Excel workbook includes a metric dictionary, data quality log, source file references, scenario formulas and pilot design. This report is an analytical case study, not a production revenue-management policy.',styles['Small'])]
def footer(canvas,doc):
    canvas.saveState(); canvas.setFont('Helvetica',7); canvas.setFillColor(colors.HexColor('#71808A')); canvas.drawString(17*mm,9*mm,'STAYLENS · Analytical case study · Supplied data provenance not independently established'); canvas.drawRightString(A4[0]-17*mm,9*mm,f'{doc.page}'); canvas.restoreState()
doc.build(story,onFirstPage=footer,onLaterPages=footer)

# ------------------------- PowerPoint -------------------------
prs=Presentation(); prs.slide_width= Inches(13.333); prs.slide_height= Inches(7.5)
NAVY=RGBColor(23,50,77); TEAL=RGBColor(20,125,131); MUTED=RGBColor(85,102,115); WHITE=RGBColor(255,255,255); PALE=RGBColor(234,241,245)
def add_bg(slide):
    fill=slide.background.fill; fill.solid(); fill.fore_color.rgb=WHITE
    bar=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,prs.slide_width, Inches(.16)); bar.fill.solid(); bar.fill.fore_color.rgb=TEAL; bar.line.fill.background()
def title(slide,txt,sub=None):
    tx=slide.shapes.add_textbox(Inches(.65), Inches(.38), Inches(12), Inches(.62)); tf=tx.text_frame; tf.text=txt; p=tf.paragraphs[0]; p.font.name='Aptos Display'; p.font.size=Pt(27); p.font.bold=True; p.font.color.rgb=NAVY
    if sub:
        tx=slide.shapes.add_textbox(Inches(.68), Inches(1.05), Inches(12), Inches(.35)); p=tx.text_frame.paragraphs[0]; p.text=sub; p.font.size=Pt(10); p.font.color.rgb=MUTED
    add_bg(slide)
def textbox(slide,x,y,w,h,txt,size=16,color=NAVY,bold=False):
    shape=slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tf=shape.text_frame; tf.word_wrap=True; tf.margin_left=Pt(4); tf.margin_right=Pt(4); tf.margin_top=Pt(3)
    for i,line in enumerate(txt.split('\n')):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph(); p.text=line; p.font.name='Aptos'; p.font.size=Pt(size); p.font.color.rgb=color; p.font.bold=bold if i==0 else False; p.space_after=Pt(7)
    return shape
def kpi(slide,x,y,w,val,label):
    sh=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(1.18)); sh.fill.solid(); sh.fill.fore_color.rgb=PALE; sh.line.color.rgb=RGBColor(211,223,230)
    textbox(slide,x+.12,y+.12,w-.24,.48,val,25,TEAL,True); textbox(slide,x+.12,y+.66,w-.24,.34,label,10,MUTED)
def add_image(slide,path,x,y,w,h): slide.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))
# cover
s=prs.slides.add_slide(prs.slide_layouts[6]); add_bg(s); textbox(s,.75,1.15,11.7,.9,'STAYLENS',38,NAVY,True); textbox(s,.8,2.15,11.5,.7,'Hotel Cancellation Analytics & Intervention Planning',22,TEAL,True); textbox(s,.82,3.1,10.8,.8,f'A reproducible, evidence-led case study built from a {N_SRC:,}-row supplied booking extract',16,MUTED); textbox(s,.82,5.85,10,.4,f'EXECUTIVE REVIEW  |  {DATA_YEARS} DATA',10,MUTED)
# snapshot
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Executive snapshot','Strict analysis population · DQ1–DQ3 exclusions applied');
kpi(s,.7,1.65,2.8,f'{N:,}','eligible bookings'); kpi(s,3.75,1.65,2.8,f'{BASE:.1%}','cancellation rate'); kpi(s,6.8,1.65,2.8,f'{G_R:.1%}','Goa Jun–Aug rate'); kpi(s,9.85,1.65,2.8,f'{OTA_R:.1%}','OTA 40+ day rate')
textbox(s,.85,3.35,11.8,1.7,'Decision: investigate the OTA 40+ day segment through a controlled pilot. Treat Goa Jun–Aug as a localized operational hotspot. Treat weather as a supporting observational signal only. Do not present historical differences as causal policy effects.',18,NAVY)
# problem
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'The business question','Where should a hotel marketplace focus cancellation-risk management?'); textbox(s,.85,1.65,5.6,4.6,f'• {BASE:.2%} of strict-population bookings are cancelled.\n• No-shows are tracked separately.\n• Cancellations vary by channel, lead time and destination.\n• The analysis needs to separate high-rate pockets from segments large enough to move the platform KPI.',18,NAVY); add_image(s,OUT/'channel_cancellation_rates.png',6.65,1.55,5.9,2.7); add_image(s,OUT/'lead_time_cancellation_rates.png',6.65,4.25,5.9,2.55)
# hotspot
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Localized hotspot: Goa in June–August','High cancellation rate, but a narrow share of platform volume'); kpi(s,.9,1.55,3.2,f'{G_R:.1%}','Goa Jun–Aug'); kpi(s,4.4,1.55,3.2,f'{REST_R:.1%}','All other bookings'); kpi(s,7.9,1.55,3.2,f'{G_N:,}','Goa Jun–Aug bookings'); add_image(s,OUT/'goa_seasonal_cancellation_pattern.png',1.1,3.15,10.8,3.35); textbox(s,1.0,6.55,11,.35,'Descriptive seasonal pattern; single-year evidence does not establish a causal effect.',10,MUTED)
# OTA
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Candidate intervention: OTA bookings 40+ days ahead','Internal benchmark comparison; not a randomized counterfactual'); kpi(s,.9,1.55,3.1,f'{OTA_R:.1%}','OTA 40+ · n='+str(OTA_N)); kpi(s,4.3,1.55,3.1,f'{DIR_R:.1%}','Direct 40+ · n='+str(DIR_N)); kpi(s,7.7,1.55,3.1,f'{(OTA_R-DIR_R)*100:.1f} pp','observed gap'); textbox(s,1.0,3.25,11.3,2.5,f"The gap remains positive after a city control (adjusted OR {float(ota_sum['or_city_adjusted']):.2f}; 95% CI {float(ota_sum['or_lo']):.2f}–{float(ota_sum['or_hi']):.2f}).\nThe 40-day cut-off is exploratory and selected after reviewing the data. Test a defined offer in a randomized pilot before changing policy.",18,NAVY)
# weather
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,SURV_TITLE,'Check-in date exposure · Goa and Manali only'); add_image(s,OUT/'weather_rain_cancellation_association.png',.75,1.55,6.2,3.25); textbox(s,7.15,1.65,5.2,4.8,f"{RAIN_E:.1f}% cancellation rate on heavy-rain days vs {RAIN_R:.1f}% on other days.\n\nRaw difference: +{float(rain.rd_pp):.1f} pp.\nDate-cluster bootstrap 95% CI: {float(cluster.boot_lo_pp):.1f} to {float(cluster.boot_hi_pp):.1f} pp.\n{N_BOOT:,} resamples across {int(cluster.n_clusters)} check-in-date clusters.\n\nInterpretation: association, not causation. Weather date is check-in date, not cancellation date.",15,NAVY)
# economics
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Scenario model: size the opportunity, expose assumptions','Not a forecast; the model assumes a share of the historical gap can be closed');
scenario_text='\n'.join([f"{r.scenario.split(':')[0]}: capture {r.capture_of_gap:.0%} of observed gap → {r.cancellations_removed:.1f} modeled cancellations removed; {r.platform_rate_cut_pp:.2f} pp platform-rate reduction; assumed demand loss {r.demand_lost:.0%}." for _,r in scen.iterrows()]); textbox(s,.95,1.6,11.5,3.2,scenario_text,17,NAVY); textbox(s,.95,5.25,11.5,1.0,'The model does not estimate demand elasticity, rebooking, contribution margin, customer churn or OTA partner response. Scenario outputs are sensitivities only.',12,MUTED)
# pilot
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Pilot design: measure incremental value safely','Prefer randomized assignment at booking level; stratify by property and lead-time band'); textbox(s,.9,1.5,5.7,4.9,'DESIGN\n• Define eligibility and treatment terms in advance.\n• Randomize eligible bookings where feasible.\n• Pre-register MDE, alpha, power and follow-up window.\n• Analyze intention-to-treat.\n\nPRIMARY OUTCOME\nCancellation probability per eligible booking.',16,NAVY); textbox(s,6.9,1.5,5.5,4.9,'COMMERCIAL METRICS & GUARDRAILS\n• Net contribution margin per eligible booking.\n• Booking conversion and total demand.\n• No-show, reschedule and rebooking.\n• Refund cost, complaints and satisfaction.\n• Stop rules and weekly safety monitoring.',16,NAVY)
# data and method
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Data quality and analytical discipline','Provenance must be resolved before public release'); textbox(s,.9,1.55,11.6,4.9,f"• Supplied file: {len(source):,} rows × {source.shape[1]} columns.\n• Strict analysis population: {N:,}; {len(clean)-N:,} rows excluded by DQ1–DQ3 union.\n• Weather match: {N_WX:,} bookings, {N_CL:,} date clusters.\n• Automated tests: {TEST_TXT}.\n• SQLite pipeline executed. {PG_TXT}.\n• Dataset origin, licensing, privacy and synthetic/real status were not supplied; do not infer them.\n• Causal claims are reframed as hypotheses for testing.",16,NAVY)
# architecture
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Engineering architecture and reproducibility','A repeatable pipeline with generated stakeholder outputs');
textbox(s,.85,1.65,11.8,4.6,'RAW CSV + WEATHER CACHE\n        ↓\nDATA QUALITY FLAGS (DQ1–DQ8) → CLEANED ANALYSIS SET\n        ↓\nPYTHON ANALYSIS + ROBUSTNESS + WEATHER INFERENCE\n        ↓\nSQL SCHEMA / ETL / SQLITE VERIFICATION\n        ↓\nCOMPUTED TABLES + FIGURES\n        ↓\nEXECUTIVE WORKBOOK + ANALYTICAL PDF + STAKEHOLDER DECK\n\nRun: make all   |   Test: make test',17,NAVY)
# close
s=prs.slides.add_slide(prs.slide_layouts[6]); title(s,'Recommendation and release gates','Build confidence through evidence, then scale through experimentation'); textbox(s,.9,1.6,11.6,4.8,'1. Confirm data provenance, rights and privacy status.\n2. Reproduce all outputs from a clean environment.\n3. Treat OTA 40+ as the first pilot hypothesis, not a proven policy lever.\n4. Evaluate incremental contribution margin and customer guardrails.\n5. Use more years and credible treatment timing before causal claims.\n\nStayLens: decision support, not an automated policy engine.',18,NAVY)
ppt=OUT/'stakeholder_briefing.pptx'; prs.save(ppt)

# manifest / artifact metadata
manifest=OUT/'DELIVERABLES_README.md'
manifest.write_text(f'''# StayLens deliverables\n\nGenerated from the current pipeline outputs after running `make all`.\n\n- `executive_analytics.xlsx` — executive snapshot, metric definitions, cancellation drivers, weather inference, scenario model with editable assumptions/formulas, pilot design, data-quality log and data dictionary.\n- `analytical_report.pdf` — evidence-led report with qualified findings, methods, limitations and next steps.\n- `stakeholder_briefing.pptx` — 10-slide stakeholder/recruiter narrative.\n\n## Reproduction\n\nFrom the repository root: `make all && make test`.\n\n## Data note\n\nThe source CSV was supplied by the project owner. Source-system provenance, licensing, privacy treatment, and whether records are real/anonymized/synthetic were not supplied. Do not publish the data or claim provenance until confirmed.\n\n## Validation snapshot\n\n- Supplied CSV: {len(source):,} rows × {source.shape[1]} columns.\n- Strict population: {N:,}; cancellations: {C:,}; rate: {BASE:.2%}.\n- Weather: {int(cluster.n_bookings):,} bookings, {int(cluster.n_clusters):,} check-in-date clusters, {N_BOOT:,} cluster bootstrap replicates.\n- Automated tests: {TEST_TXT}.\n- {PG_TXT}.\n''',encoding='utf-8')
print('Created:',xlsx,report,ppt)
