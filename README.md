# StayLens: Hotel Cancellation Analytics & Intervention Planning

**An end-to-end, reproducible analytics case study: data quality, cancellation drivers, SQL verification (SQLite and PostgreSQL), statistical inference, intervention sizing and executive reporting, built on a 12,000-row hotel booking extract.**

> **Read this first.** Every finding here is a *descriptive association*, not a causal effect. Scenario numbers are assumption-based sensitivities, not forecasts. The provenance and redistribution rights of the booking extract are unconfirmed, so the raw data is **not** in this repository ([`data/README.md`](data/README.md)).

## What this project answers

Where should a hotel marketplace focus cancellation-risk management, and how should it test whether an intervention works?

## Key findings

All figures use the *strict* population (11,661 of 12,000 rows, after the DQ1–DQ3 exclusions). No-shows are reported separately and are not counted as cancellations.

| # | Finding | Result | How to read it |
|---|---|---|---|
| 1 | Platform baseline | **19.16%** cancelled (2,234 / 11,661) | Descriptive rate. |
| 2 | Goa, Jun–Aug | **43.3%** (88 / 203) vs **18.7%** across all other bookings | A high-rate but narrow slice (1.74% of volume), found after inspecting a city × month heatmap. Not a proven seasonal effect. |
| 3 | OTA bookings made 40+ days ahead | **26.8%** (339 / 1,264) vs **18.6%** for Direct at 40+ days (114 / 613) | City-adjusted odds ratio 1.59 (95% CI 1.25–2.02). Direct is not a randomised counterfactual. Modelled scenarios shift the platform rate by **0.2–0.9 pp**. |
| 4 | Heavy-rain check-in days (Goa and Manali) | **37.2% vs 22.7%**, +14.4 pp | Holm-adjusted p = **0.0005**; day-clustered bootstrap 95% CI **+5.8 to +22.9 pp**. Observational. See the caveats below. |
| 5 | Data quality | **339 / 12,000** rows flagged by the DQ1–DQ3 union | Flagged rows are kept in the audit output and excluded from the strict analysis. |

### Caveats that matter for each finding

- **The weather result is mostly a Goa result.** Goa alone is +21.2 pp. Manali is +5.5 pp with a 95% interval of −5.6 to +16.1, so it cannot be distinguished from zero. Within Goa in Jun–Aug the difference is +9.5 pp (p = 0.24). The rain finding and the Goa hotspot overlap and are not independent evidence. Only 63 check-in dates are "heavy-rain" dates.
- **The 40-day threshold is a natural boundary, not a tuned optimum.** `lead_days` takes only seven values (2, 7, 15, 25, 40, 60, 90). Rates are flat at about 17–18% up to 25 days, then step to 24.9% at 40 days. The cut-point was still chosen after looking at the data, so the gap may be slightly optimistic.
- **Weather is measured on the check-in date**, from a roughly 25 km ERA5 grid, not what the guest saw when deciding to cancel. The extract has no cancellation timestamps.
- **The pilot, as currently sized, is underpowered.** A 26-week randomised test (316 bookings per arm at this extract's volume) can only detect a 9.5 pp drop, which is larger than the entire 8.2 pp OTA–Direct gap. Detecting a 4 pp drop would take about 142 weeks at this volume. Re-size with real platform volume before committing (`results/tables/q4_pilot_mde.csv`, `q4_pilot_power.csv`).
- **The 12% "industry benchmark"** used in some charts is a project assumption without a cited source.
- **The economics are stress tests.** They do not estimate price elasticity, rebooking, contribution margin, lifetime value or partner response.

## Deliverables

Pre-built, generated from the files in `results/`:

| File | Contents |
|---|---|
| [`deliverables/analytical_report.pdf`](deliverables/analytical_report.pdf) | Five-page evidence-led report with uncertainty and recommendations |
| [`deliverables/executive_analytics.xlsx`](deliverables/executive_analytics.xlsx) | KPI definitions, drivers, weather inference, scenario assumptions, pilot design, DQ log, data dictionary |
| [`deliverables/stakeholder_briefing.pptx`](deliverables/stakeholder_briefing.pptx) | 11-slide stakeholder narrative |

## Data availability

The raw booking extract and every row-level derived file (the cleaned CSV, the booking-level weather join and the SQLite database) are **not published**. Aggregate outputs under `results/` are kept as reference artefacts. To reproduce the booking-level analysis, obtain an authorised copy and place it at `data/raw/hotel_bookings.csv`. The owner attestation (source, licence, privacy treatment, real vs. synthetic) is still open in [`data/README.md`](data/README.md).

## Quick start

Python 3.11 or 3.12 (CI runs both).

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt                    # pinned runtime + ruff + coverage

# Works without the raw data
make test          # unit suite; data-dependent tests skip themselves when the CSV is absent
make lint          # ruff: syntax errors + full pyflakes set

# Needs data/raw/hotel_bookings.csv
make all           # quality -> drivers -> SQL -> sizing -> scorecard -> robustness -> weather -> monitor -> docs -> tests -> deliverables
make reproduce     # clean-room rebuild; compares every result CSV
make help          # all targets
```

The weather step reads committed ERA5 cache files in `data/external/era5/`, so it runs offline. A cache refresh needs internet. Each step also runs as a module, for example `PYTHONPATH=src python -m staylens.analysis.data_quality <csv>`, or after `pip install -e .`.

## How it is built

```text
src/staylens/
  paths.py                 project root, resolved once
  analysis/                data_quality (validated data contract), cancellation_drivers, sql_verify,
                           intervention_sizing, robustness, scorecard, stats_core (shared, cross-checked maths)
  weather/                 impact module: ERA5 merge, city-specific P90 thresholds, date-cluster bootstrap
  reporting/               deliverables module: workbook, PDF and deck, all numbers read from results/
  dashboard/               optional Streamlit explorer (kpis.py is unit-tested)
config/scorecard_config.json  lever weights and judgement scores with reasons (edit, don't recode)
sql/                       schema, transactional ETL, triggers, one file per query, COMMENT ON data dictionary
tests/                     Python, SQLite, PostgreSQL-evidence, weather and drift-guard tests
tools/                     docs generator, weekly p-chart monitor, PostgreSQL verifier, clean-room reproducer
docs/                      methodology, data dictionary, architecture, rollout, reviewer guide
```

Design choices worth knowing:

- **Auditable data quality.** Rules DQ1–DQ8 flag rows rather than silently dropping them, and overlapping rule counts are reported alongside their union.
- **No typed-in numbers in reports.** The PDF, deck and workbook read from `results/`, and a drift-guard test fails if a headline figure is hard-coded.
- **Re-run-safe SQL.** Schema, triggers and ETL can be applied twice with unchanged counts, in both SQLite and PostgreSQL.
- **Hand-written statistics, cross-checked.** Logistic regression, Wilson intervals and power calculations are tested against closed forms, a scipy optimiser and Monte-Carlo simulation. Two optional `statsmodels` comparisons are skipped unless it is installed.
- **Judgement is explicit.** Scorecard confidence and risk scores are analyst opinions stored with reasons, with three weight sets showing what you would have to believe for another lever to rank first.

## Verification status

Measured on 2026-12-03 in the full build, with the raw data present (details: [`docs/implementation_review.md`](docs/implementation_review.md)):

- `make all` exits 0. The suite has 135 tests, none failing.
- A clean-room rebuild reproduces all 34 result CSVs byte-identically.
- PostgreSQL 16: schema, triggers and comments apply twice; 14/14 SQL checks and 12/12 real-data comparisons pass ([`results/data/postgres_verification.json`](results/data/postgres_verification.json)).
- The headline figures above were recomputed independently from the booking data and match.

In this public snapshot, without the raw CSV, `make test` still passes, with the data-dependent tests skipped.

**Not yet verified:** a GitHub Actions run; installation from the exact pins (no lock file yet, `make lock` needs internet); a launch of the real Streamlit page; coverage.py coverage (indicative in-process figure is about 41%); independent comparison of the weather bootstrap against `statsmodels`; review by a second person ([`docs/REVIEWER_GUIDE.md`](docs/REVIEWER_GUIDE.md)).

## Known limitations and next steps

1. Settle data provenance and privacy, then decide whether the extract can be published.
2. Re-size the pilot with real platform volume and finance inputs (contribution margin, refund cost, rebooking rate).
3. Pre-register the pilot (eligibility, outcome window, MDE, stopping rules, intention-to-treat analysis).
4. Obtain cancellation timestamps, so weather and policy exposure can be measured at the time of the decision.
5. Add a lock file and a green CI run, then raise test coverage on the script-style analysis steps.

More detail: [`docs/METHODOLOGY_AND_LIMITATIONS.md`](docs/METHODOLOGY_AND_LIMITATIONS.md), [`docs/MONITORING_AND_ROLLOUT.md`](docs/MONITORING_AND_ROLLOUT.md), [`docs/PIPELINE_ARCHITECTURE.md`](docs/PIPELINE_ARCHITECTURE.md), [`docs/AI_ASSISTANCE.md`](docs/AI_ASSISTANCE.md).

## License

MIT for the project code. It does not grant any rights to the booking extract or to third-party weather data (ERA5 via Open-Meteo); confirm data rights before redistribution.

## Author

Suvam Priyaranjan Sahoo · [Portfolio](https://suvampriyaranjansahooportfolio.vercel.app/) · [LinkedIn](https://linkedin.com/in/suvam-priyaranjan-sahoo-18b7412bb) · [GitHub](https://github.com/suvampriyaranjansahoo)
