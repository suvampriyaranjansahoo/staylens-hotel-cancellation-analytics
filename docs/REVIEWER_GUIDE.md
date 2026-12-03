# Independent reviewer guide

For the person who has not seen this project before. Budget about 45 minutes. Do not ask the author for help: if a step needs help, that is a finding.

1. Clone or unzip into an empty folder. Place the supplied CSV at `data/raw/hotel_bookings.csv` (see `data/README.md`).
2. Create a fresh virtual environment (Python 3.11 or 3.12) and run `pip install -r requirements.txt -r requirements-dev.txt`. Note any resolver error.
3. Run `make all`. It must finish without an error. Note the wall time.
4. Run `make reproduce ARGS=--install`. Every row must read `identical` or `numerically equal`.
5. With a PostgreSQL server available, run `make pg-verify`; expect `12/12 checks passed`.
6. Open `deliverables/analytical_report.pdf`. Pick five numbers from the executive summary and find each in `results/tables/` or `results/weather/`.
7. Read `docs/METHODOLOGY_AND_LIMITATIONS.md`. For each recommendation in the report, write down whether the report claims causation, and whether the evidence would support that.
8. Run `make lock` and commit `requirements.lock` if step 2 passed.

Sign-off: name, date, Python and OS versions, steps that failed or were unclear, and anything in the report you would not repeat to a hiring manager or finance lead.
