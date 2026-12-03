# StayLens pipeline architecture

```mermaid
flowchart TD
    A[Supplied hotel_bookings.csv] --> B[01 Data quality flags DQ1-DQ8]
    B --> C[Cleaned audit extract + DQ log]
    C --> D[02 Cancellation drivers]
    C --> E[03 SQL schema / load / SQLite verification]
    C --> F[04 Intervention sizing]
    C --> G[05 Robustness checks]
    C --> H[Weather merge + date-cluster inference]
    D --> I[Computed tables and figures]
    E --> I
    F --> I
    G --> I
    H --> I
    C --> M[Weekly p-chart monitor prototype]
    M --> I
    I --> N[Generated docs: results catalogue + data dictionary]
    CFG[config/scorecard_config.json] --> S[06 Lever scorecard]
    F --> S --> I
    SC[src/staylens/analysis/stats_core.py] -.-> D
    SC -.-> F
    E -.-> PG[tools/verify_postgres.py: same CSV into PostgreSQL, compared with pandas]
    I --> T[Test suite + recorded pass count]
    T --> J
    I --> J[Executive workbook]
    I --> K[Analytical PDF]
    I --> L[Stakeholder presentation]
```

## Reproduction contract

- `make reproduce` rebuilds everything in a copy that has no `results/` or `deliverables/` and compares every result CSV with this checkout (34/34 byte-identical on 2026-12-03).
- `make pg-verify` is separate from `make all` because it needs a PostgreSQL server; its record is `results/data/postgres_verification.json`.
- `make all`: runs the full analysis, regenerates the docs, runs the tests and generates the three stakeholder artifacts (stops at the first failing step).
- SQL layer is re-run safe: `schema.sql` is `IF NOT EXISTS`, triggers are drop-then-create, and `etl_load.sql` reloads in one transaction that empties the targets first (`sql/README.md`).
- Every figure in the PDF, deck and workbook is derived from `results/`; `tests/test_docs_in_sync.py` fails if a typed-in figure reappears in the report builder.
- `make test`: runs the offline Python and SQLite tests, including metric-drift guards.
- Raw data and row-level derived files remain excluded from Git by default; the owner-provided project ZIP contains the input for local reproducibility.
- Weather cache files make the analysis reproducible without a live weather request when the cache covers the required city/date range.
