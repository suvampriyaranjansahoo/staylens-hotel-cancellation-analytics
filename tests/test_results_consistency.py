"""Drift guard for the README and coordinated deliverable inputs."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, unittest
import pandas as pd
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read(*p):
    with open(os.path.join(ROOT,*p),encoding='utf-8') as f:return f.read()
def table(*p):return pd.read_csv(os.path.join(ROOT,*p))

_NEEDED=[os.path.join(ROOT,'results','tables','q4_roadmap.csv'),
         os.path.join(ROOT,'results','data','hotel_bookings_clean.csv')]   # row-level file is not published; run `make quality` locally
@unittest.skipUnless(all(os.path.exists(f) for f in _NEEDED),'needs results/tables/q4_roadmap.csv and results/data/hotel_bookings_clean.csv (run `make all` with the raw CSV)')
class TestReadmeNumbers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme=read('README.md')
        cls.clean=table('results','data','hotel_bookings_clean.csv')
        cls.weather=table('results','weather','results.csv')
        cls.cluster=table('results','weather','cluster_robustness.csv')
        cls.roadmap=table('results','tables','q4_roadmap.csv').iloc[0]
    def test_baseline_matches_strict_analysis_population(self):
        d=self.clean[self.clean.valid_strict.astype(bool)]
        rate=(d.booking_status=='Cancelled').mean()*100
        self.assertIn(f'{rate:.2f}%',self.readme)
        self.assertIn(f'{len(d):,}',self.readme)
    def test_ota_segment_and_scenario_range_are_present(self):
        r=self.roadmap
        self.assertIn(f'{r.rate*100:.1f}%',self.readme)
        self.assertIn(f'{r.benchmark_rate*100:.1f}%',self.readme)
        self.assertIn(f'{r.pp_low:.1f}',self.readme)
        self.assertIn(f'{r.pp_high:.1f}',self.readme)
    def test_weather_headline_and_cluster_interval_are_present(self):
        r=self.weather[(self.weather.outcome=='cancel') & self.weather.exposure.str.startswith('Heavy rain') & (self.weather.scope=='Pooled')].iloc[0]
        c=self.cluster[self.cluster.scope=='Pooled'].iloc[0]
        self.assertIn(f'{r.rate_exposed*100:.1f}%',self.readme)
        self.assertIn(f'{r.rate_ref*100:.1f}%',self.readme)
        self.assertIn(f'{r.rd_pp:.1f} pp',self.readme)
        self.assertIn(f'{r.holm_p_family_of_3_pooled_cancel:.4f}',self.readme)
        self.assertIn(f'{c.boot_lo_pp:+.1f}',self.readme)
        self.assertIn(f'{c.boot_hi_pp:+.1f}',self.readme)
    def test_artifact_builder_uses_computed_weather_results(self):
        code=read('src','staylens','reporting','deliverables.py')
        self.assertIn("pd.read_csv(W/'cluster_robustness.csv')",code)
        self.assertIn("pd.read_csv(W/'results.csv')",code)
        self.assertIn('executive_analytics.xlsx',code)
        self.assertIn('analytical_report.pdf',code)
        self.assertIn('stakeholder_briefing.pptx',code)

class TestArtifactPresence(unittest.TestCase):
    """Artifacts are generated locally; CI may skip this if no raw-data build is included."""
    def test_artifacts_exist_when_deliverables_directory_is_populated(self):
        d=os.path.join(ROOT,'deliverables')
        if not os.path.isdir(d): self.skipTest('deliverables not built')
        for f in ['executive_analytics.xlsx','analytical_report.pdf','stakeholder_briefing.pptx']:
            p=os.path.join(d,f)
            if not os.path.exists(p): self.skipTest('deliverables not built in this checkout')
            self.assertGreater(os.path.getsize(p),10000)

class TestNoStaleReferences(unittest.TestCase):
    """Every documented source path must exist."""
    PATH=__import__('re').compile(r'(?<![\w/])((?:src|tools|config|sql|docs|tests|analysis|weather|reports|dashboard)/[\w./-]+\.(?:py|sql|md|csv|json|pdf))')
    SCRIPT=__import__('re').compile(r'\b(0\d_[a-z_]+\.py)\b')
    def test_mentioned_files_exist(self):
        bad=[]
        for dirpath,dirs,files in os.walk(ROOT):
            dirs[:]=[d for d in dirs if d not in ('.git','results','__pycache__','cache','.venv','archive','audits')]
            for f in files:
                if not f.endswith(('.py','.sql','.md','.yml')) or f in ('test_results_consistency.py','CHANGELOG.md'):continue
                p=os.path.join(dirpath,f)
                try:
                    with open(p,encoding='utf-8') as fh:text=fh.read()
                except Exception:continue
                for m in self.PATH.findall(text):
                    if not os.path.exists(os.path.join(ROOT,m)):bad.append((f,m))
                for m in self.SCRIPT.findall(text):
                    bad.append((f,m))   # numbered script names no longer exist; any mention is stale
        self.assertEqual(bad,[])

if __name__=='__main__':unittest.main(verbosity=2)
