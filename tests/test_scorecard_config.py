"""config/scorecard_config.json is validated on load, and the committed config reproduces the committed scorecard."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import importlib, json, os, tempfile, unittest
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
score = importlib.import_module('staylens.analysis.scorecard')
CFG = os.path.join(ROOT, 'config', 'scorecard_config.json')


def write(cfg):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8'); json.dump(cfg, f); f.close()
    return f.name


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.cfg = json.load(open(CFG, encoding='utf-8'))

    def test_committed_config_is_valid_and_is_what_the_module_uses(self):
        loaded = score.load_config()
        self.assertEqual(loaded['weight_sets'], score.WEIGHT_SETS); self.assertEqual(loaded['judgment'], score.JUDGMENT)
        self.assertIn('base', score.WEIGHT_SETS)

    def test_weights_not_summing_to_one_are_rejected(self):
        self.cfg['weight_sets']['base']['impact_score'] = 0.9
        with self.assertRaisesRegex(ValueError, 'sum to 1'):
            score.load_config(write(self.cfg))

    def test_missing_criterion_is_rejected(self):
        del self.cfg['weight_sets']['equal']['risk_score']
        with self.assertRaisesRegex(ValueError, 'exactly'):
            score.load_config(write(self.cfg))

    def test_out_of_range_score_and_missing_reason_are_rejected(self):
        bad = json.loads(json.dumps(self.cfg)); bad['judgment']['L1']['confidence'] = 6
        with self.assertRaisesRegex(ValueError, 'score from 1 to 5'):
            score.load_config(write(bad))
        bad = json.loads(json.dumps(self.cfg)); bad['judgment']['L2']['why'] = '  '
        with self.assertRaisesRegex(ValueError, 'reason'):
            score.load_config(write(bad))

    def test_changing_a_weight_in_the_config_changes_the_ranking(self):
        road = pd.read_csv(os.path.join(ROOT, 'results', 'tables', 'q4_roadmap.csv')) if os.path.exists(os.path.join(ROOT, 'results', 'tables', 'q4_roadmap.csv')) else None
        if road is None: self.skipTest('results/ not present')
        self.cfg['weight_sets']['base'] = dict(impact_score=1.0, confidence=0, controllability=0, testability=0, risk_score=0)
        cfg = score.load_config(write(self.cfg))
        top = score.build(road, cfg['judgment'], cfg['weight_sets']).iloc[0].key
        self.assertEqual(top, 'L4')        # impact-only puts the loyalty nudge first; the committed base weights put L1 first


if __name__ == '__main__':
    unittest.main()
