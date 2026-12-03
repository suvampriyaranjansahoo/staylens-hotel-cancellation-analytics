"""Guards the reproducibility contract: runtime requirements stay exactly pinned."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lines(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip() and not l.startswith('#')]


class TestPins(unittest.TestCase):
    def test_runtime_requirements_are_exact_pins(self):
        for l in lines('requirements.txt'):
            self.assertRegex(l, r'^[A-Za-z0-9_.\-]+==\d+(\.\d+)*$', f'not an exact pin: {l}')

    def test_no_duplicate_packages(self):
        names = [re.split('==', l)[0].lower() for l in lines('requirements.txt')]
        self.assertEqual(len(names), len(set(names)))

    def test_dev_and_dashboard_files_extend_runtime_pins(self):
        for f in ('requirements-dev.txt', 'requirements-dashboard.txt'):
            self.assertIn('-r requirements.txt', lines(f))

    def test_ci_matrix_matches_supported_python(self):
        ci = open(os.path.join(ROOT, '.github', 'workflows', 'ci.yml'), encoding='utf-8').read()
        versions = re.search(r'python-version:\s*\[([^\]]*)\]', ci).group(1)
        self.assertNotIn('3.10', versions, 'numpy/scipy pins in requirements.txt need Python 3.11+')


if __name__ == '__main__':
    unittest.main()
