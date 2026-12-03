"""Clean-room reproduction check: does `make all` rebuild every result from the inputs alone?

What it does
  1. copies the project to a temporary directory WITHOUT results/ and deliverables/ (so nothing can be reused)
  2. optionally (--install) builds a fresh virtualenv and installs the exact pins from requirements.txt
  3. runs `make all` there
  4. compares every CSV the pipeline writes with the copy in this checkout: byte-identical, or numerically equal within
     --rtol (default 1e-9), else DIFFERENT. Figures are not compared (PNG bytes change with the matplotlib version).
  5. prints a table and exits 0 only if nothing is different and nothing is missing

Run:   python tools/reproduce_check.py            (uses the current Python and installed packages)
       python tools/reproduce_check.py --install  (fresh venv from the pins; needs internet)
This is the mechanical half of an independent review. It does not replace a second person following README.md.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'results', 'deliverables', '.git', '__pycache__', '.venv', '.lockenv', '.ruff_cache', 'htmlcov'}
COMPARE = ['results/tables/*.csv', 'results/weather/*.csv', 'results/data/data_quality_log.csv', 'results/data/hotel_bookings_clean.csv']


def copy_project(dst):
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel = os.path.relpath(dirpath, ROOT)
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in filenames:
            if f.endswith(('.pyc', '.coverage')) or f == 'coverage.xml':
                continue
            shutil.copy2(os.path.join(dirpath, f), os.path.join(dst, rel, f))


def same_numbers(a, b, rtol):
    try:
        x, y = pd.read_csv(a), pd.read_csv(b)
    except Exception:
        return False
    if x.shape != y.shape or list(x.columns) != list(y.columns):
        return False
    for c in x.columns:
        if pd.api.types.is_numeric_dtype(x[c]) and pd.api.types.is_numeric_dtype(y[c]):
            if not np.allclose(x[c].to_numpy(float), y[c].to_numpy(float), rtol=rtol, atol=1e-12, equal_nan=True):
                return False
        elif not x[c].astype(str).equals(y[c].astype(str)):
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--install', action='store_true', help='fresh venv with the exact pins from requirements.txt (needs internet)')
    ap.add_argument('--rtol', type=float, default=1e-9)
    ap.add_argument('--keep', action='store_true', help='keep the temporary directory and print its path')
    args = ap.parse_args()
    if not os.path.exists(os.path.join(ROOT, 'data', 'raw', 'hotel_bookings.csv')):
        sys.exit('data/raw/hotel_bookings.csv is required (see data/README.md)')
    tmp = tempfile.mkdtemp(prefix='staylens_repro_')
    work = os.path.join(tmp, 'StayLens')
    try:
        copy_project(work)
        py = sys.executable
        if args.install:
            subprocess.run([sys.executable, '-m', 'venv', os.path.join(tmp, 'venv')], check=True)
            py = os.path.join(tmp, 'venv', 'bin', 'python')
            subprocess.run([py, '-m', 'pip', 'install', '-q', '-r', os.path.join(work, 'requirements.txt')], check=True)
        print(f'running `make all` in a results-free copy ({work}) with {py}')
        r = subprocess.run(['make', 'all', f'PY={py}'], cwd=work, capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stdout[-3000:], r.stderr[-3000:])
            sys.exit('make all FAILED in the clean copy')
        rows, bad = [], 0
        for pat in COMPARE:
            for f in sorted(glob.glob(os.path.join(ROOT, pat))):
                rel = os.path.relpath(f, ROOT); g = os.path.join(work, rel)
                if not os.path.exists(g):
                    status = 'MISSING'
                elif open(f, 'rb').read() == open(g, 'rb').read():
                    status = 'identical'
                elif same_numbers(f, g, args.rtol):
                    status = 'numerically equal'
                else:
                    status = 'DIFFERENT'
                bad += status in ('MISSING', 'DIFFERENT')
                rows.append((rel, status))
        w = max(len(a) for a, _ in rows)
        for a, s in rows:
            print(f'  {a:{w}s}  {s}')
        n_id = sum(s == 'identical' for _, s in rows); n_eq = sum(s == 'numerically equal' for _, s in rows)
        print(f'\n{len(rows)} files compared: {n_id} byte-identical, {n_eq} numerically equal, {bad} different or missing')
        sys.exit(1 if bad else 0)
    finally:
        if args.keep:
            print('kept', tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
