"""Single source of truth for where the project lives, found by walking up to pyproject.toml.
Every module imports ROOT from here instead of counting directory levels, so files can move without breaking paths."""
from pathlib import Path


def _find_root():
    for p in Path(__file__).resolve().parents:
        if (p / 'pyproject.toml').exists() and (p / 'Makefile').exists():
            return p
    raise RuntimeError('StayLens project root (pyproject.toml + Makefile) not found above ' + str(Path(__file__)))


ROOT_PATH = _find_root()
ROOT = str(ROOT_PATH)
