"""Generated docs must list everything that exists, and the report builder must not carry typed-in figures."""
import _bootstrap  # noqa: F401  (puts src/ on sys.path)
import glob, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import build_docs            # noqa: E402


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


class TestDocsInSync(unittest.TestCase):
    def test_results_readme_lists_every_results_file(self):
        readme = read('results', 'README.md')
        files = [os.path.relpath(f, ROOT).replace(os.sep, '/')
                 for f in glob.glob(os.path.join(ROOT, 'results', '**', '*'), recursive=True)
                 if os.path.isfile(f) and not f.endswith('README.md') and 'MOCK' not in f]
        self.assertTrue(files)
        for f in files:
            self.assertIn(f'`{f}`', readme, f'{f} is missing from results/README.md - run `make docs`')

    def test_every_catalogued_file_still_exists_or_is_ignored_output(self):
        ignorable = ('hotel_bookings.sqlite', 'test_summary.json', 'postgres_verification.json', 'bookings_with_weather.csv', 'insight_draft.md', 'hotel_bookings_clean.csv')
        for f in build_docs.CATALOGUE:
            if not f.endswith(ignorable):
                self.assertTrue(os.path.exists(os.path.join(ROOT, f)), f'catalogue entry has no file: {f}')

    def test_data_dictionary_covers_every_staging_column(self):
        text = read('docs', 'DATA_DICTIONARY.md')
        cols = build_docs.staging_columns()
        self.assertEqual(len(cols), 28)
        for c in cols:
            self.assertIn(f'`{c}`', text)

    def test_dictionary_definitions_match_staging_table(self):
        self.assertEqual(build_docs.staging_columns(), list(build_docs.RAW_DEF))

    def test_report_builder_has_no_typed_in_headline_figures(self):
        src = read('src', 'staylens', 'reporting', 'deliverables.py')
        for token in ['37.2', '22.7', '14.44', '19.16', '12,000', '65/65', '63/63', '1,561', '645 ', '5,000', '2.83%', '(88 / 203)']:
            self.assertNotIn(token, src, f'typed-in figure {token!r} in deliverables.py: derive it from results/ instead')


if __name__ == '__main__':
    unittest.main()
