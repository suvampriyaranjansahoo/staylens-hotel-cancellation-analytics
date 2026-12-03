# Publication readiness checklist

## Evidence and analytical integrity
- [x] Supplied booking extract is included in the local working build and the pipeline has been executed.
- [x] Strict analysis population and data-quality exclusions are recorded.
- [x] Weather day-cluster bootstrap results are generated from cached weather data.
- [x] Historical differences are described as associations, not causal effects.
- [x] Executive workbook, analytical report and stakeholder presentation are generated from computed outputs.
- [ ] Confirm booking dataset source, licensing, privacy treatment and real/synthetic status.
- [ ] Confirm whether the raw CSV may be committed to a public repository; `.gitignore` excludes it by default.

## Engineering and reproducibility
- [x] SQLite schema, triggers and ETL are re-run safe.
- [x] PostgreSQL schema, trigger and data-load checks have been executed against a live PostgreSQL service; see `results/data/postgres_verification.json`.
- [x] Automated test results are recorded in `results/data/test_summary.json`.
- [ ] Rebuild in a clean environment using the documented Python version and exact dependency pins.
- [ ] Observe a successful GitHub Actions run, including the PostgreSQL job.
- [ ] Launch and manually review the optional dashboard.
- [ ] Have an independent reviewer reproduce the analysis from a clean clone.

## Public release
- [ ] Complete the data-owner attestation in `data/README.md`.
- [ ] Review all third-party data attribution and redistribution terms.
- [ ] Confirm no personal, confidential or restricted data is committed.
- [ ] Verify README instructions and all deliverable links from the GitHub repository page.
- [ ] Publish only after all unresolved data-governance items are resolved or explicitly excluded.
