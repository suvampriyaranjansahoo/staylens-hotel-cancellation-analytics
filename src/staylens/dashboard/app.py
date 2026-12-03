"""Optional StayLens KPI explorer.   Run:  pip install -r requirements-dashboard.txt && make quality && make dashboard

Reads results/data/hotel_bookings_clean.csv (made by `make quality`). Every rate is a descriptive association on the
strict analysis population; nothing here is a causal estimate or a forecast.
"""
import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))   # src/, so `streamlit run` works without PYTHONPATH
from staylens.dashboard import kpis  # noqa: E402

st.set_page_config(page_title='StayLens cancellation explorer', layout='wide')
st.title('StayLens: cancellation explorer')
st.caption('Descriptive associations on the strict analysis population (DQ1-DQ3 exclusions). Not causal effects. '
           'Data provenance is unconfirmed; see data/README.md.')

if not os.path.exists(kpis.CLEAN):
    st.error('results/data/hotel_bookings_clean.csv not found. Run `make quality` first.')
    st.stop()


@st.cache_data
def get():
    return kpis.load()


d = get()
with st.sidebar:
    st.header('Filters')
    cities = st.multiselect('Property city', sorted(d.property_city.unique()))
    channels = st.multiselect('Booking channel', sorted(d.booking_channel.unique()))
    bands = st.multiselect('Lead time (days)', kpis.LEAD_LABELS)
    months = st.multiselect('Check-in month', list(range(1, 13)))
f = kpis.apply_filters(d, cities, channels, bands, months)
if f.empty:
    st.warning('No bookings match these filters.')
    st.stop()

h, base = kpis.headline(f), kpis.headline(d)
c1, c2, c3, c4 = st.columns(4)
c1.metric('Bookings in view', f'{h["n"]:,}')
c2.metric('Cancellations', f'{h["cancels"]:,}')
c3.metric('Cancellation rate', f'{h["rate"]:.1%}', f'{(h["rate"] - base["rate"]) * 100:+.1f} pp vs all bookings')
c4.metric('95% Wilson interval', f'{h["lo"]:.1%} to {h["hi"]:.1%}')
if h['n'] < kpis.MIN_N:
    st.warning(f'Only {h["n"]} bookings in view: treat this rate as indicative at best.')


def show(title, by, order=None):
    t = kpis.rate_table(f, by)
    st.subheader(title)
    col_a, col_b = st.columns([2, 3])
    plot = t.set_index(by)[['rate']].reindex(order) if order else t.set_index(by)[['rate']]
    col_a.bar_chart(plot)
    col_b.dataframe(t.assign(rate=(t.rate * 100).round(1), lo=(t.lo * 100).round(1), hi=(t.hi * 100).round(1))
                    .rename(columns={'rate': 'rate %', 'lo': 'lo %', 'hi': 'hi %'}), hide_index=True)


show('By booking channel', 'booking_channel')
show('By lead time', 'lead_band', order=kpis.LEAD_LABELS)
show('By check-in month', 'month')
show('By property city', 'property_city')
