# StayLens pipeline.  `make all` = full analysis + tests + executive deliverables.
# Any failing step stops the run (shell is strict: -e -u -o pipefail).
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
PY  ?= python3
CSV ?= data/raw/hotel_bookings.csv
export PYTHONPATH := src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: help install install-dev quality drivers sql load-db sizing scorecard robustness weather report deliverables \
        test lint coverage coverage-lite check lock dashboard docs monitor pg-verify reproduce clean all

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'

install:         ## runtime dependencies (exact pins)
	$(PY) -m pip install -r requirements.txt
install-dev:     ## + ruff and coverage
	$(PY) -m pip install -r requirements-dev.txt

quality:         ## data-quality contract, flags and log
	$(PY) -m staylens.analysis.data_quality $(CSV)
drivers:         ## cancellation drivers
	$(PY) -m staylens.analysis.cancellation_drivers
sql:             ## build SQLite DB, verify SQL against pandas, prove ETL re-run safety
	$(PY) -m staylens.analysis.sql_verify $(CSV)
load-db: sql     ## alias for `sql`
sizing:          ## intervention sizing
	$(PY) -m staylens.analysis.intervention_sizing
scorecard:       ## lever scorecard
	$(PY) -m staylens.analysis.scorecard
robustness:      ## robustness checks on the real data
	$(PY) -m staylens.analysis.robustness
weather:         ## weather association with date-cluster bootstrap
	$(PY) -m staylens.weather.impact --csv $(CSV)
test:            ## unit tests; records results/data/test_summary.json for the report
	$(PY) tools/record_tests.py
deliverables:    ## executive workbook, PDF report, stakeholder deck (numbers come from results/)
	$(PY) -m staylens.reporting.deliverables
report: deliverables

monitor:         ## weekly p-chart prototype -> results/tables/q6_weekly_control_chart.csv
	$(PY) tools/monitor_check.py

docs:            ## regenerate results/README.md and docs/DATA_DICTIONARY.md from the files themselves
	$(PY) tools/build_docs.py

lint:            ## ruff: syntax errors + the full pyflakes set (blocking)
	$(PY) -m ruff check .
coverage:        ## line coverage of the test suite
	$(PY) -m coverage run -m unittest discover -s tests
	$(PY) -m coverage report
	$(PY) -m coverage xml
coverage-lite:   ## indicative in-process line coverage with no extra package (see tools/line_coverage_lite.py)
	$(PY) tools/line_coverage_lite.py
check: lint test ## what CI runs on every push

pg-verify:       ## load the real CSV into PostgreSQL (needs PGHOST/PGUSER/PGPASSWORD/PGDATABASE) and compare with pandas
	$(PY) tools/verify_postgres.py $(CSV)
reproduce:       ## clean-room check: rebuild everything in a results-free copy and compare every CSV (add ARGS=--install for a fresh venv)
	$(PY) tools/reproduce_check.py $(ARGS)

lock:            ## regenerate requirements.lock from a clean venv (needs internet)
	rm -rf .lockenv && $(PY) -m venv .lockenv
	.lockenv/bin/pip install -r requirements.txt
	.lockenv/bin/pip freeze > requirements.lock
	rm -rf .lockenv
dashboard:       ## optional Streamlit explorer (pip install -r requirements-dashboard.txt)
	$(PY) -m streamlit run src/staylens/dashboard/app.py

clean:           ## remove generated/cache files that `make all` recreates
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf .coverage coverage.xml htmlcov .lockenv .ruff_cache
	rm -f results/data/hotel_bookings.sqlite results/data/test_summary.json

all: quality drivers sql sizing scorecard robustness weather monitor docs test deliverables
