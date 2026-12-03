"""Executes src/staylens/dashboard/app.py top to bottom against a stub `streamlit`, so a typo, a bad column name or a wrong call
shape in the page is caught without installing Streamlit. This is NOT a substitute for launching the real page once
(`make dashboard`): the stub accepts any widget call, so it cannot find Streamlit API misuse."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, runpy, sys, types, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN = os.path.join(ROOT, 'results', 'data', 'hotel_bookings_clean.csv')


class Stop(Exception):
    pass


class Widget:
    def __init__(self, log): self.log = log
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def __getattr__(self, name):
        def call(*a, **k):
            self.log.append(name); return Widget(self.log)
        return call


def make_stub(selections):
    st = types.ModuleType('streamlit'); log = []; st.log = log
    st.cache_data = lambda f: f
    def cols(spec): return [Widget(log) for _ in range(spec if isinstance(spec, int) else len(spec))]
    st.columns = cols
    st.sidebar = Widget(log)
    def stop(): raise Stop()
    st.stop = stop
    def multiselect(label, options, *a, **k): log.append('multiselect'); return selections.get(label, [])
    st.multiselect = multiselect
    def fallback(name):
        def call(*a, **k):
            log.append(name); return Widget(log)
        return call
    st.__getattr__ = fallback
    return st


class TestApp(unittest.TestCase):
    def run_app(self, selections):
        if not os.path.exists(CLEAN): self.skipTest('run `make quality` first (results/data/hotel_bookings_clean.csv)')
        stub = make_stub(selections); old = sys.modules.get('streamlit'); sys.modules['streamlit'] = stub
        old_path = list(sys.path); sys.modules.pop('staylens.dashboard.kpis', None)
        try:
            try: runpy.run_path(os.path.join(ROOT, 'src', 'staylens', 'dashboard', 'app.py'), run_name='__main__')
            except Stop: pass
        finally:
            sys.path[:] = old_path
            if old is None: sys.modules.pop('streamlit', None)
            else: sys.modules['streamlit'] = old
        return stub.log

    def test_unfiltered_page_renders_all_sections(self):
        log = self.run_app({})
        self.assertGreaterEqual(log.count('metric'), 4); self.assertGreaterEqual(log.count('subheader'), 4)
        self.assertGreaterEqual(log.count('bar_chart'), 4); self.assertGreaterEqual(log.count('dataframe'), 4)

    def test_filtered_page_renders(self):
        log = self.run_app({'Property city': ['Goa'], 'Booking channel': ['OTA']})
        self.assertIn('metric', log)

    def test_empty_filter_result_warns_and_stops_before_any_metric(self):
        log = self.run_app({'Property city': ['No Such City']})
        self.assertIn('warning', log); self.assertNotIn('metric', log)


if __name__ == '__main__':
    unittest.main()
