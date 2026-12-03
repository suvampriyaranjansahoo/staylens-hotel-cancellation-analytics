<div align="center">

# StayLens
### Hotel Cancellation Analytics & Intervention Planning

**From booking records to cancellation intelligence, risk segmentation, and testable business decisions.**

<p>
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/SQL-SQLite%20%7C%20PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="SQL">
  <img src="https://img.shields.io/badge/Methods-Statistical%20Inference-7057ff" alt="Statistical inference">
  <img src="https://img.shields.io/badge/Testing-135%20tests-informational" alt="135 tests">
  <img src="https://img.shields.io/badge/License-MIT-2ea44f" alt="MIT">
</p>

[Explore findings](#-the-story-in-60-seconds) · [See visuals](#-visual-findings) · [Open deliverables](#-ready-to-review-deliverables) · [Run locally](#-run-it-locally)

</div>

---

> [!IMPORTANT]
> **Interpretation first:** all findings are descriptive associations, not causal effects. Scenario values are assumption-based sensitivities, not forecasts. The booking extract's provenance and redistribution rights remain unconfirmed; raw and row-level derived data are intentionally excluded from this public repository. See [`data/README.md`](data/README.md).

## The business problem

Cancellations leave hotels with uncertain demand, inventory and revenue. A useful analytics workflow must do more than report one overall cancellation rate: it should show **where risk is concentrated, how robust the signal is, and what a hotel should test next**.

StayLens is an end-to-end analytics case study built around that decision. It combines data-quality controls, Python analysis, SQL verification in SQLite and PostgreSQL, statistical inference, intervention sizing, monitoring concepts, and stakeholder-ready reporting.

**The decision question:** *Where should a hotel marketplace focus cancellation-risk management, and how should it test whether an intervention works?*

## The story in 60 seconds

<table>
<tr>
<td width="25%" align="center">
<strong>19.16%</strong><br>
<sub>STRICT-POPULATION CANCELLATION RATE</sub><br>
<sub>2,234 of 11,661 bookings</sub>
</td>
<td width="25%" align="center">
<strong>43.3%</strong><br>
<sub>GOA · JUNE–AUGUST</sub><br>
<sub>88 of 203 bookings</sub>
</td>
<td width="25%" align="center">
<strong>26.8%</strong><br>
<sub>OTA · 40+ DAY LEAD TIME</sub><br>
<sub>339 of 1,264 bookings</sub>
</td>
<td width="25%" align="center">
<strong>+14.4 pp</strong><br>
<sub>HEAVY-RAIN ASSOCIATION</sub><br>
<sub>37.2% vs 22.7%</sub>
</td>
</tr>
</table>

All headline rates use the **strict analysis population**: 11,661 of 12,000 rows after DQ1–DQ3 exclusions. No-shows are reported separately and are not counted as cancellations.

| What the analysis found | Evidence | Why a decision-maker should care |
|---|---:|---|
| Overall cancellation baseline | **19.16%** (2,234 / 11,661) | Establishes the reference rate for monitoring and scenario analysis. |
| Goa, June–August | **43.3%** (88 / 203), versus **18.7%** across other bookings | A high-rate but narrow segment: only 1.74% of booking volume. Worth investigating, not proof of a general seasonal effect. |
| OTA bookings with 40+ days' lead time | **26.8%** (339 / 1,264), versus **18.6%** for Direct (114 / 613) | City-adjusted odds ratio **1.59** (95% CI 1.25–2.02). Channel is not randomly assigned, so Direct is not a causal counterfactual. |
| Heavy-rain check-in days, Goa and Manali | **37.2% vs 22.7%**, difference **+14.4 percentage points** | Holm-adjusted *p* = **0.0005**; day-clustered bootstrap 95% CI **+5.8 to +22.9 pp**. Observational evidence. |
| Data-quality flags | **339 / 12,000** rows in the DQ1–DQ3 union | Flagged records remain visible in the audit output and are excluded from strict analysis. |

<details>
<summary><strong>How to interpret the findings — important caveats</strong></summary>

1. **Weather signal is mostly a Goa signal.** Goa alone is +21.2 pp. Manali is +5.5 pp, with a 95% interval of −5.6 to +16.1; it cannot be distinguished from zero. Within Goa in June–August, the difference is +9.5 pp (*p* = 0.24). The weather result and Goa hotspot overlap; they are not independent evidence. There are only 63 heavy-rain check-in dates.
2. **The 40-day threshold is not a tuned optimum.** `lead_days` takes only seven values (2, 7, 15, 25, 40, 60, 90). Rates are roughly 17–18% through 25 days, then 24.9% at 40 days. Because the cut-point was selected after inspecting the data, the observed gap may be optimistic.
3. **Weather is measured on check-in date**, using an approximately 25 km ERA5 grid—not the weather a guest observed when deciding to cancel. The extract has no cancellation timestamps.
4. **The proposed pilot is underpowered at the extract's volume.** A 26-week randomized test (316 bookings per arm) can detect only a 9.5 pp drop, larger than the full 8.2 pp OTA–Direct gap. Detecting a 4 pp drop would take approximately 142 weeks at this volume. Re-size using real platform volume before committing: [`q4_pilot_mde.csv`](results/tables/q4_pilot_mde.csv) and [`q4_pilot_power.csv`](results/tables/q4_pilot_power.csv).
5. **The 12% “industry benchmark”** shown in some charts is a project assumption without a cited external source.
6. **Economics are stress tests**, not forecasts. They do not estimate price elasticity, rebooking, contribution margin, lifetime value, or partner response.

</details>

## Visual findings

The figures below are generated project outputs. Select any image to open the full-size version in GitHub.

<table>
<tr>
<td width="50%">
<a href="results/figures/fig01_landscape.png"><img src="results/figures/fig01_landscape.png" alt="Cancellation landscape across hotel booking segments" width="100%"></a>
<strong>01 · Cancellation landscape</strong><br>
<sub>Where cancellation rates and booking volume concentrate.</sub>
</td>
<td width="50%">
<a href="results/figures/fig02_diagnosis.png"><img src="results/figures/fig02_diagnosis.png" alt="Diagnostic analysis of cancellation drivers" width="100%"></a>
<strong>02 · Driver diagnosis</strong><br>
<sub>Segment-level patterns that warrant investigation.</sub>
</td>
</tr>
<tr>
<td width="50%">
<a href="results/figures/fig03_rate-vs-volume.png"><img src="results/figures/fig03_rate-vs-volume.png" alt="Cancellation rate versus booking volume" width="100%"></a>
<strong>03 · Rate versus volume</strong><br>
<sub>Separates high-rate pockets from high-volume opportunities.</sub>
</td>
<td width="50%">
<a href="results/figures/fig04a_recommendation-sizing.png"><img src="results/figures/fig04a_recommendation-sizing.png" alt="Recommendation and intervention sizing" width="100%"></a>
<strong>04 · Intervention sizing</strong><br>
<sub>Scenario-based sizing to frame—not promise—potential impact.</sub>
</td>
</tr>
</table>

<details>
<summary><strong>Weather analysis visual</strong></summary>

<a href="results/weather/fig01_weather-vs-cancellations.png"><img src="results/weather/fig01_weather-vs-cancellations.png" alt="Weather exposure and cancellation association" width="100%"></a>

</details>

## From raw extract to business recommendation

```mermaid
flowchart TD
    A["Booking extract<br/>12,000 rows"] --> B["Data quality contract<br/>DQ rules & audit flags"]
    B --> C["Strict analysis population<br/>11,661 rows"]
    C --> D["Python analytics<br/>drivers & segmentation"]
    C --> E["SQL verification<br/>SQLite + PostgreSQL"]
    D --> F["Statistical inference<br/>uncertainty & robustness"]
    E --> G["Metric reconciliation"]
    F --> H["Intervention sizing<br/>scenarios & pilot design"]
    G --> H
    H --> I["Executive outputs<br/>workbook · report · briefing"]
```

### Engineering choices that make the analysis auditable

- **Data quality is explicit:** DQ1–DQ8 flag records rather than silently deleting them; overlapping rule counts and the union are reported.
- **SQL is independently checked:** analytical outputs are compared with Python results; SQLite provides an offline harness and PostgreSQL is the canonical SQL target.
- **ETL is re-run-safe:** schema, triggers, and ETL are designed to be applied twice without changing final counts.
- **Statistics are cross-checked:** logistic regression, Wilson intervals, and power calculations are tested against closed forms, a SciPy optimizer, and Monte Carlo simulation.
- **Reports are data-driven:** PDF, slide deck, and workbook read from `results/`; a drift-guard test checks that headline figures are not typed directly into report code.
- **Judgement is labelled:** scorecard weights and analyst-assigned scores are stored with reasons, with alternative weight sets to show sensitivity.

## Ready-to-review deliverables

| Deliverable | What a reviewer gets |
|---|---|
| [**Analytical report · PDF**](deliverables/analytical_report.pdf) | Five-page evidence-led narrative with uncertainty, caveats, and recommendations. |
| [**Executive analytics · Excel**](deliverables/executive_analytics.xlsx) | KPI definitions, cancellation drivers, weather inference, scenario assumptions, pilot design, DQ log, and data dictionary. |
| [**Stakeholder briefing · PowerPoint**](deliverables/stakeholder_briefing.pptx) | 11-slide stakeholder narrative, designed to explain the problem, findings, and decisions. |

**Suggested review order:** start with the stakeholder briefing, inspect the workbook for metric definitions and assumptions, then use the report for the evidence and limitations.

## Technical architecture

| Layer | Implementation |
|---|---|
| Data processing | Python, Pandas, NumPy |
| Analytical modules | Data quality, cancellation drivers, intervention sizing, robustness, scorecard |
| Statistical methods | Logistic regression, Wilson intervals, Holm adjustment, date-cluster bootstrap |
| Database | SQLite, PostgreSQL, transactional ETL, triggers, SQL data dictionary |
| Weather | ERA5 daily cache, city-specific P90 thresholds, date-cluster bootstrap |
| Reporting | Excel workbook, PDF report, PowerPoint briefing |
| Optional exploration | Streamlit dashboard |
| Quality controls | unittest suite, Ruff, CI workflow, clean-room reproduction tooling |

<details>
<summary><strong>Repository map</strong></summary>

```text
staylens-hotel-cancellation-analytics/
├── src/staylens/
│   ├── analysis/       # data quality, drivers, SQL checks, sizing, robustness
│   ├── weather/        # ERA5 merge, exposure analysis, clustered inference
│   ├── reporting/      # workbook, PDF and slide generation
│   └── dashboard/      # optional Streamlit explorer
├── sql/                # schema, ETL, triggers, queries and SQL tests
├── tests/              # Python, SQL, weather and drift-guard tests
├── tools/              # monitoring, docs, PostgreSQL and reproduction tools
├── config/             # editable scorecard assumptions and weights
├── data/
│   └── README.md       # data provenance, availability and usage policy
├── results/
│   ├── figures/        # aggregate analytical visuals
│   ├── tables/         # aggregate analytical outputs
│   └── data/           # aggregate QA and verification evidence
├── deliverables/       # PDF, Excel, PowerPoint and supporting charts
├── docs/               # methodology, architecture, rollout and reviewer guide
├── .github/workflows/  # CI configuration
├── Makefile
├── pyproject.toml
└── README.md
```

</details>

## Run it locally

### 1 · Requirements

- Python **3.11 or 3.12**
- `make`
- Raw extract only if you want to reproduce the booking-level analysis
- PostgreSQL 16 only for the PostgreSQL verification target

### 2 · Create an environment

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate

# Windows PowerShell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3 · Install development dependencies

```bash
python -m pip install -r requirements-dev.txt
```

### 4 · Run checks without the private dataset

```bash
make test
make lint
```

Data-dependent tests skip themselves when `data/raw/hotel_bookings.csv` is absent.

### 5 · Reproduce the full analysis (authorised data required)

Place an authorised extract at `data/raw/hotel_bookings.csv`, then run:

```bash
make all
```

The full pipeline runs quality checks, cancellation-driver analysis, SQL verification, intervention sizing, scorecard, robustness, weather analysis, monitoring, documentation, tests, and deliverable generation.

Useful targets:

| Command | Purpose |
|---|---|
| `make help` | List all available targets |
| `make test` | Run the test suite |
| `make lint` | Run Ruff checks |
| `make all` | Run the full analytical pipeline |
| `make reproduce` | Clean-room rebuild and compare result CSVs |
| `make dashboard` | Launch the optional Streamlit explorer |
| `make pg-verify` | Verify the SQL workflow against PostgreSQL (requires configured database) |

The weather step uses committed ERA5 cache files in `data/external/era5/` and can run offline. Refreshing the cache requires internet access.

<details>
<summary><strong>PostgreSQL verification notes</strong></summary>

Configure `PGHOST`, `PGUSER`, `PGPASSWORD`, and `PGDATABASE`, then run:

```bash
make pg-verify
```

**Warning:** the verification script tears down and rebuilds the project's tables in the configured database. Use a dedicated test database, never a production database.

</details>

## Verification status

Measured on **3 December 2026** in the full build, with the raw extract present. See [`docs/implementation_review.md`](docs/implementation_review.md).

| Check | Recorded result |
|---|---|
| Full pipeline | `make all` exited successfully |
| Automated tests | **135 tests**, none failing |
| Clean-room reproduction | All **34 result CSVs** reproduced byte-identically |
| PostgreSQL 16 | Schema, triggers and comments applied twice; **14/14 SQL checks** passed |
| PostgreSQL vs real-data comparisons | **12/12 comparisons** passed |
| Public snapshot | `make test` runs without raw data; data-dependent tests skip |

<details>
<summary><strong>Known verification gaps — do not mistake these for completed checks</strong></summary>

- A successful GitHub Actions run has not yet been observed.
- Installation from a generated lock file has not been verified; no lock file is committed.
- The real Streamlit page has not yet been launched and manually reviewed.
- `coverage.py` coverage is not yet measured to a satisfactory level (the indicative in-process figure is approximately 41%).
- The weather bootstrap has not been independently compared against `statsmodels`.
- A second-person review is still pending.

See [`docs/REVIEWER_GUIDE.md`](docs/REVIEWER_GUIDE.md) for review instructions.

</details>

## Data availability & responsible use

The raw booking extract, cleaned booking-level CSV, booking-level weather join, and SQLite database are **not published**. Aggregate outputs under `results/` are retained as reference artefacts.

To reproduce the booking-level analysis, obtain an authorised copy and place it at:

```text
data/raw/hotel_bookings.csv
```

The owner attestation—source, licence, privacy treatment, and whether the extract is real or synthetic—is still open in [`data/README.md`](data/README.md). Do not infer the dataset's provenance from its structure or the analytical results.

The project code is licensed under MIT. That licence does **not** grant rights to the booking extract or third-party weather data (ERA5 via Open-Meteo); confirm applicable data rights and attribution before redistribution.

## Limitations & next steps

1. Resolve data provenance, privacy treatment, and redistribution rights with the data owner.
2. Re-size the intervention pilot using real platform volume and finance inputs (contribution margin, refund cost, rebooking rate).
3. Pre-register a pilot: eligibility, outcome window, minimum detectable effect, stopping rules, and intention-to-treat analysis.
4. Obtain cancellation timestamps so weather and policy exposure can be measured at the time of the cancellation decision.
5. Add a dependency lock file, observe a green GitHub Actions run, and improve coverage for script-style analysis modules.

Further reading: [Methodology & limitations](docs/METHODOLOGY_AND_LIMITATIONS.md) · [Pipeline architecture](docs/PIPELINE_ARCHITECTURE.md) · [Monitoring & rollout](docs/MONITORING_AND_ROLLOUT.md) · [Weather insight](docs/WEATHER_INSIGHT.md) · [AI assistance disclosure](docs/AI_ASSISTANCE.md).

---

<div align="center">

### Built to connect analytical rigor with business decisions.

**Suvam Priyaranjan Sahoo**  
[Portfolio](https://suvampriyaranjansahooportfolio.vercel.app/) · [LinkedIn](https://linkedin.com/in/suvam-priyaranjan-sahoo-18b7412bb) · [GitHub](https://github.com/suvampriyaranjansahoo)

<sub>Independent portfolio case study · Hotel cancellation analytics · Statistical investigation · Business decision support</sub>

</div>
