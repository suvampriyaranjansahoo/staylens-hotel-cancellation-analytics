# Methodology, assumptions and limitations

## Population and data quality

The supplied CSV contains 12,000 rows and 28 columns. The primary analysis set is `valid_strict`, excluding DQ1 invalid stays, DQ2 booking-before-signup records and DQ3 zero-room bookings. The strict population has 11,661 rows. It contains 2,234 `Cancelled` rows (19.16%) and separately records `No-Show` rows.

All source rows remain in the cleaned audit output with flags. The DQ log reports overlapping rule counts and the union; do not add individual rule counts to calculate the number of unique excluded rows.

## Descriptive findings

### Goa June–August

Goa check-ins in June–August: 88 cancellations / 203 bookings = 43.35%. All other bookings: 2,146 / 11,458 = 18.73%. The slice is only 1.74% of strict-population bookings. This is a descriptive hotspot. A one-year extract does not provide sufficient pre-period history to support a causal DiD interpretation or establish a stable seasonal effect.

### OTA 40+ days

OTA 40+ day bookings: 339 / 1,264 = 26.82%. Direct Website 40+ day bookings: 114 / 613 = 18.60%. City-adjusted odds ratio is 1.588 (95% CI 1.249–2.020). The gap is positive in 6 of 9 cities with enough bookings. The OTA × month interaction p-value is 0.1455; this tests drift in the historical gap across months, not parallel trends under a treatment. The 40-day cut-off was selected after looking at the data, so the apparent separation may be optimistic.

### Weather

Weather analysis covers 1,561 bookings in Goa and Manali with a matched check-in date. There are 645 unique city/date pairs. Heavy-rain check-in days (city-specific 90th percentile thresholds) show a pooled cancellation rate of 37.2% (55/148) versus 22.7% (321/1,413) on other days. Raw risk difference is +14.44 pp (Newcombe 95% CI +6.74 to +22.74 pp); Holm-adjusted p=0.000515 for the family of three pooled cancellation tests.

A date-cluster bootstrap resamples entire check-in dates (5,000 replicates). The pooled interval is +5.83 to +22.94 pp; bootstrap p=0.0004. The association remains positive after accounting for bookings sharing a check-in date. The city + month adjusted odds ratio is 1.99 (95% CI 1.35–2.94).

Limitations: weather is assigned on check-in date rather than cancellation date; ERA5 is a gridded estimate rather than the guest's observed weather; only two cities are included; residual confounding remains; within Goa June–August alone the difference is imprecise and not statistically distinguishable from zero (p=0.240; 95% CI −4.51 to +23.19 pp). The result is an association, not evidence that rain causes cancellations.

## Causal inference boundary

The current data is observational, single-year and lacks cancellation timestamps, cancellation reasons, policy exposure, and multiple pre-intervention periods. Therefore:

- Do not call the Goa DiD contrast a causal effect.
- Do not call Direct Website the counterfactual for OTA bookings.
- Do not claim a refund policy will reduce cancellations by the modeled scenario amount.
- Treat all recommendations as hypotheses requiring prospective evaluation.

## Pilot design

Prefer booking-level randomized assignment within eligible OTA 40+ day bookings, stratified by property and lead-time band. Pre-register eligibility, treatment, outcome window, MDE, alpha, power, stopping rules and analysis. Analyze intention-to-treat. Track cancellation rate and incremental contribution margin, with guardrails for conversion, booking volume, no-shows, reschedules, rebooking, refunds, complaints and satisfaction.

If randomization is infeasible, use a staggered rollout with credible comparison units and multiple pre-periods; document spillovers and test pre-trends. Do not rely on a single pre-period or a non-significant interaction as proof of parallel trends.

## Business economics

The scenario model estimates the arithmetic effect of capturing a share of the observed OTA-versus-Direct cancellation-rate gap. It does not estimate causal treatment effects. Demand-loss assumptions are stress scenarios, not measured elasticities. Revenue at risk is not contribution margin; a production decision requires variable costs, rebooking probability, refunds, distribution commissions, channel migration and customer lifetime value.

## Provenance and privacy

No data source, export date, licensing terms, privacy statement, anonymization declaration or synthetic/real status accompanied the supplied CSV. The project makes no claim about these. Confirm the rights and privacy status before public upload. The source file includes customer identifiers and customer-name-like fields; assess whether they are personal data even if they appear pseudonymous.

## Statistical cross-checks

The logistic regression, Wilson interval and power / minimum-detectable-effect functions are hand-written (no statsmodels dependency) and live in `src/staylens/analysis/stats_core.py` and `src/staylens/weather/impact.py`. `tests/test_crosscheck.py` compares each with an independent route: the closed-form odds ratio and Woolf standard error for a 2x2 table, a general-purpose scipy optimiser, a finite-difference Hessian for the standard errors, scipy's own Wilson interval, an exact power function and a 20,000-replicate Monte-Carlo simulation for sample size, and scikit-learn when installed. Two further comparisons with statsmodels run automatically if it is installed and are otherwise skipped. The date-cluster bootstrap and sandwich covariance in the weather module are tested on synthetic data with a known answer (`tests/test_weather_pipeline.py`, `tests/test_robustness.py`); they have not been compared with a statsmodels or fixest run.

## Lever scorecard inputs

`impact_score` is computed from `results/tables/q4_roadmap.csv`. Confidence, controllability, testability and risk are analyst judgments, stored with their reasons in `config/scorecard_config.json`; changing a score or weight there changes the ranking without code edits, and the three weight sets in the config show what would have to be believed for another lever to rank first.
