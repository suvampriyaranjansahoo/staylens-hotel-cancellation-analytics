"""Run the unit-test suite and record the outcome in results/data/test_summary.json.

The report builder reads that file, so the pass count quoted in the PDF/deck/workbook is the real
count from the last run and not a typed-in number. Exit code is non-zero if anything fails.
"""
import json, os, sys, time, unittest, platform

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, 'tests'), top_level_dir=os.path.join(ROOT, 'tests'))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    bad = len(result.failures) + len(result.errors)
    summary = dict(total=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                   skipped=len(result.skipped), passed=result.testsRun - bad - len(result.skipped),
                   python=platform.python_version(), recorded_utc=time.strftime('%Y-%m-%d', time.gmtime()))
    out = os.path.join(ROOT, 'results', 'data')
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'test_summary.json'), 'w') as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
