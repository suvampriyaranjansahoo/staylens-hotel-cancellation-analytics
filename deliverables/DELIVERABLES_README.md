# Stakeholder deliverables

These files are generated from the current analysis outputs by `make deliverables`.

| File | Purpose |
|---|---|
| `executive_analytics.xlsx` | Executive KPIs, definitions, cancellation segments, weather evidence, scenario assumptions, pilot design, data-quality log and data dictionary |
| `analytical_report.pdf` | Evidence-led analytical report covering findings, uncertainty, methods, limitations and recommendations |
| `stakeholder_briefing.pptx` | Concise presentation for stakeholder and portfolio walkthroughs |

Supporting figures in this directory are reusable exports for documentation and presentations.

## Reproduction

From the repository root, run `make all` and `make test`.

## Data governance

The supplied booking extract has not been accompanied by source-system provenance, licensing terms, privacy treatment, or confirmation of whether records are real, anonymized or synthetic. Do not publish the raw CSV or claim a provenance status until the data owner confirms the relevant details. See [`../data/README.md`](../data/README.md).
