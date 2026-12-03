# StayLens audit, current project state (2026-12-03)

Scope: the 18 workstreams of the improvement plan (Phases 1 to 4), the file-by-file matrix, and the analytical claims. Everything below was checked by running it in this build environment unless marked otherwise.

## 1. Score

Scoring rule: Done = 1, Partial = 0.5, Not done = 0, over 18 workstreams.

| | Done | Partial | Not done | Score |
|---|---|---|---|---|
| Project as received, re-verified | 10 | 7 | 1 | 13.5 / 18 = **75.0%** |
| After this pass (earlier project state) | 11 | 6 | 1 | 14.0 / 18 = **77.8%** |

The earlier project state audit scored itself 11 / 6 / 1. Workstream 8 is downgraded: its "Done" rested on SQLite, and the PostgreSQL load path failed on the real CSV (finding F1).

The remaining 22% is blocked by four things this environment cannot supply: your answers as data owner, internet access (lock file, exact pins), a GitHub Actions run, and a second person. None is a coding gap.

## 2. The 18 workstreams

| # | Workstream | Before | After | Evidence and what is open |
|---|---|---|---|---|
| 1 | Raw data and provenance | Partial | Partial | CSV present and contract-validated (12,000 x 28). Source, licence, real/synthetic status unknown: owner table added to `data/README.md`. **Owner must fill in.** |
| 2 | Pin dependencies | Partial | Partial | Exact pins in `requirements.txt`; no `requirements.lock` (`make lock` needs internet). |
| 3 | End-to-end automation | Done | Done | `make all` exit 0 from clean; from a results-free copy it initially failed (F2), now passes. |
| 4 | Robustness on real data | Done | Done | `results/tables` robustness outputs reproduce byte-identically. |
| 5 | Cluster-robust weather | Done | Done | `cluster_robustness.csv`, 645 date clusters, 5,000 bootstrap replicates; reproduces identically. |
| 6 | Report numbers from outputs | Done | Done | Drift guard test; PostgreSQL and test-count statements now derived too (F3). |
| 7 | Causal review | Done | Done | Language is observational throughout; one year of data means pre-trends cannot be tested, and the methodology says so. |
| 8 | ETL idempotency and schema | Partial* | **Done** | SQLite and PostgreSQL 16.15: ETL run twice, counts unchanged; bug F1 found and fixed. *Rescored from the self-reported Done. |
| 9 | Version management | Partial | Partial | `.python-version`, CI matrix; no lock, no container. |
| 10 | Data dictionary | Done | Done | `docs/DATA_DICTIONARY.md` plus `COMMENT ON` for 5 tables and 35 columns, tested. |
| 11 | Extended tests | Partial | Partial | 88 to 135 tests, 0 failing, 2 skipped. In-process line coverage 41.5% (`make coverage-lite`); importable modules mostly 83-100%, script-style steps 02/03/04 and the report builder 0% by construction (covered by drift tests and the pipeline). The >80% target is not met. |
| 12 | CI improvements | Partial | Partial | ruff passes (full pyflakes now blocking); every PostgreSQL step was run by hand on a live server. The workflow has **not run on GitHub**. |
| 13 | Dashboard | Partial | Partial | Executed against a stub Streamlit (3 tests); the real page has not been launched. |
| 14 | Stakeholder reporting | Done | Done | Report, deck and workbook regenerate. |
| 15 | Lineage diagram | Done | Done | `docs/PIPELINE_ARCHITECTURE.md` updated. |
| 16 | Rollout plan | Done | Done | `docs/MONITORING_AND_ROLLOUT.md`. |
| 17 | Monitoring | Done | Done | p-chart prototype and test. |
| 18 | Independent review | Not done | Not done | `docs/REVIEWER_GUIDE.md` and `make reproduce` prepared; needs a second person. My clean-room run is the author side, not an independent review. |

## 3. Files from the matrix

| File | Status | Note |
|---|---|---|
| `data_quality.py` | Done | Importable functions, `validate_schema` contract, 18 unit tests; outputs byte-identical to before. Pandera not adopted (own validator). |
| `cancellation_drivers.py` | Partial | Shared maths extracted to `stats_core.py` and cross-checked; body stays script-style. No parallel-trend test is possible with one year. |
| `sql_verify.py` | Done | Reads `sql/queries/`; now backed by a PostgreSQL run. |
| `intervention_sizing.py` | Partial | Power functions extracted and tested; business parameters (capture shares, demand-loss) still in the script, not in a config. |
| `robustness.py` | Done | Runs on real data. |
| `scorecard.py` | Done | JSON config validated on load; sensitivity via three weight sets. No tornado chart. |
| `weather_impact.py` | Done | Cluster bootstrap and cluster-robust OR; own logit agrees with `stats_core`. Not compared with statsmodels or fixest. |
| `build_deliverables.py` | Done | |
| `schema.sql`, triggers, `test_postgres.sql` | Done | 14/14 on PostgreSQL 16.15, applied twice, teardown and rebuild. |
| `etl_load.sql` | Done | Bug F1 fixed. |
| `queries.sql` | Done | Split into `sql/queries/`. No benchmarks or materialised views (not needed at 12,000 rows). |
| Figures | Partial | All script-generated now; saved at 190 dpi, not 300; colour-blind safety not checked. |
| `requirements.txt` | Partial | Pinned, no lock. |
| `ci.yml` | Partial | See workstream 12. |
| `Makefile`, `README.md`, `CHANGELOG.md`, `LICENSE`, weather cache | Done | |
| `src/staylens/analysis/` to `src/` move | Declined | Pure rename; would touch the Makefile, CI, tests and every doc path for no analytical gain. |

## 4. Defects found and fixed in this pass

- **F1. The documented PostgreSQL load failed on the real data.** `review_rating` is `6.0` in the CSV; staging typed it `SMALLINT`. SQLite coerces silently, so earlier project state never saw it. Fixed (`DECIMAL(4,1)` plus cast); verified by `make pg-verify`.
- **F2. A clean-room `make all` failed.** The docs test required a committed evidence file that only exists when `results/` is present. Found only by `make reproduce`.
- **F3. Deliverables misstated verification.** They said PostgreSQL was never executed, and quoted "131/133 passed" without the skips. Now derived from evidence files.
- **F4.** 18 unused imports; `fig04a/b` with no generator; the logistic regression duplicated in two scripts and the power maths untestable inside a script.
- **F5.** Two of my own new tests had wrong expectations and one fixture was inconsistent; all caught by running them, none were product bugs.

## 5. Independent re-computation of headline claims

Recomputed from the raw CSV with separate code (no pipeline modules):

| Claim | Report | Recomputed |
|---|---|---|
| Rows excluded by DQ1 to DQ3 | 339 of 12,000 | 339 |
| Overall cancellation rate (strict population) | 19.16% | 19.16% |
| Goa Jun-Aug vs all other | 43.3% vs 18.7% | 43.3% vs 18.7% |
| OTA vs Direct, lead time 40+ days | 26.8% vs 18.6% | 26.8% vs 18.6% |
| Excess OTA cancellations at full capture | 103.9; 0.89 pp of platform | 103.9; 0.891 pp |
| PostgreSQL counts (customers, properties, bookings, reviews, DQ issues) | 800, 60, 11,661, 4,949, 393 | match SQLite and pandas |

Not independently recomputed: the weather statistics (bootstrap, adjusted odds ratio) beyond the cross-checks in section 6 of the tests.

## 6. Not verified

GitHub Actions execution; installation from the exact pins (this build used Python 3.13 and newer libraries); real Streamlit launch; coverage.py figures; statsmodels agreement (two tests skip until it is installed); any human review.

## 7. What unblocks the rest

| Item | Who | Command or action |
|---|---|---|
| Provenance, licence, privacy | You | Fill the table in `data/README.md` |
| Lock file and exact-pin run | Anyone with internet | `make lock`, then `make reproduce ARGS=--install` |
| Green CI, coverage threshold | Push to GitHub | Read the three jobs; set threshold from the coverage artifact |
| Dashboard | Anyone | `pip install -r requirements-dashboard.txt && make dashboard` |
| Independent review | A second person | `docs/REVIEWER_GUIDE.md` |
