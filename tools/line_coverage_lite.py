"""Interim line-coverage figure that needs no third-party package (uses Python 3.12+ `sys.monitoring`).

Why it exists: coverage.py is the real tool (`make coverage`, run in CI). Where it cannot be installed, this gives a
reproducible in-process number instead of none. It differs from coverage.py in two ways: it counts only code objects
that the test process itself executes (a script run in a subprocess shows 0%), and its notion of an "executable line"
is the interpreter's line table, not coverage.py's. Treat the percentage as indicative, and do not set a CI threshold from it.

Run:  python tools/line_coverage_lite.py          prints a per-file table and the total
"""
import collections
import contextlib
import dis
import io
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = [os.path.join(ROOT, d) + os.sep for d in ('src', 'tools')]


def executable_lines(path):
    with open(path, encoding='utf-8') as f:
        code = compile(f.read(), path, 'exec')
    lines = set()

    def walk(c):
        lines.update(ln for _, ln in dis.findlinestarts(c) if ln)
        for k in c.co_consts:
            if isinstance(k, types.CodeType):
                walk(k)
    walk(code)
    return lines


def main():
    if not hasattr(sys, 'monitoring'):
        sys.exit('needs Python 3.12+ (sys.monitoring); use `make coverage` with coverage.py instead')
    mon, tool = sys.monitoring, sys.monitoring.COVERAGE_ID
    mon.use_tool_id(tool, 'staylens-lite')
    hit = collections.defaultdict(set)

    def on_line(code, ln):
        if code.co_filename.startswith(tuple(DIRS)):
            hit[code.co_filename].add(ln)
            return None
        return mon.DISABLE
    mon.register_callback(tool, mon.events.LINE, on_line)
    mon.set_events(tool, mon.events.LINE)
    sys.path.insert(0, os.path.join(ROOT, 'src')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, 'tests'), top_level_dir=os.path.join(ROOT, 'tests'))
    with contextlib.redirect_stdout(io.StringIO()):
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    mon.set_events(tool, 0)
    tot = cov = 0
    files = sorted(os.path.join(dp, fn) for d in DIRS for dp, _, fns in os.walk(d) for fn in fns if fn.endswith('.py') and fn != '__init__.py')
    for p in files:
        e = executable_lines(p); h = hit.get(p, set()) & e
        tot += len(e); cov += len(h)
        print(f'{os.path.relpath(p, ROOT):52s} {len(e):5d} lines {len(h):5d} hit {len(h) / max(len(e), 1) * 100:5.1f}%')
    print(f'\nTOTAL {tot} executable lines, {cov} hit = {cov / tot * 100:.1f}%  (tests run: {result.testsRun}, failed: {len(result.failures) + len(result.errors)})')
    return 1 if result.failures or result.errors else 0


if __name__ == '__main__':
    sys.exit(main())
