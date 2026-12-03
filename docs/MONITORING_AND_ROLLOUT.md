# Rollout and monitoring plan (proposal)

Status: a plan for discussion. Nothing here has been run in production, and thresholds are proposals to be agreed with the business owner. All figures are read from `results/`, not repeated here.

## 1. Rollout of the OTA 40+ day refund-tier pilot

The finding behind it is an association (OTA 40+ day bookings cancel more than Direct ones), not a measured policy effect, so the first step is an experiment, not a policy change. See `docs/METHODOLOGY_AND_LIMITATIONS.md`.

| Stage | What happens | Exit criterion |
|---|---|---|
| 0. Gates | Resolve data provenance and privacy (`data/README.md`); finance supplies contribution margin, rebooking rate and refund cost; legal and OTA partners approve the terms | Written sign-off on each |
| 1. Pre-registration | Fix eligibility (OTA, lead >= 40 days), treatment terms, primary outcome (cancellation within the outcome window), MDE, alpha, power, stopping rule, analysis (intention-to-treat) | Plan committed to the repo before launch |
| 2. Sizing | Take sample size per arm and weeks-to-complete from `results/tables/q4_pilot_power.csv` and `q4_pilot_mde.csv`; re-run with the current baseline before launch | Planned duration agreed |
| 3. Randomised pilot | Booking-level random assignment, stratified by property and lead-time band; control keeps current terms | Planned sample reached |
| 4. Readout | Intention-to-treat difference in cancellation rate with an interval, plus the guardrails below | Decision memo: scale, iterate or stop |
| 5. Scale | Only if net contribution margin is positive and guardrails hold; staged by property group | Monitoring (section 2) live before scaling |

If booking-level randomisation is impossible, use a staggered rollout with credible comparison units and several pre-periods, and test pre-trends. One pre-period and a non-significant interaction do not establish parallel trends.

Guardrails (stop or review if breached): booking conversion and total demand, no-show and reschedule rates, rebooking of freed inventory, refund cost, complaint volume and satisfaction, partner (OTA) response.

## 2. Monitoring

| Layer | Metric | Cadence | Rule (proposed) |
|---|---|---|---|
| Outcome | Weekly cancellation rate: platform, and by channel | Weekly | p-chart: alert when a week is outside baseline +/- 3 standard errors. Prototype: `tools/monitor_check.py` -> `results/tables/q6_weekly_control_chart.csv` |
| Outcome | OTA 40+ day rate vs Direct 40+ day rate | Weekly during the pilot | Review if the gap moves outside the interval from `q5_ota_gap_stability.csv` |
| Hotspots | Goa June-August rate | Weekly in season | Review on 2 consecutive weeks above the upper limit |
| Data quality | Share of rows hitting each DQ rule | Every load | Alert if a rule's share exceeds its baseline in `results/data/data_quality_log.csv` by an agreed margin; fail the load if a rule that should be 0 is not |
| Pipeline | Row counts per table, load duration, test status | Every run | `make all` must pass; the SQL layer is re-run safe (see `sql/README.md`) |
| Pilot | Guardrail metrics from section 1 | Daily to weekly | Pre-agreed stop rules |

Honest limits of the prototype: the baseline is the same extract it monitors (in-sample), so it demonstrates the mechanics only. In production, fix the baseline from a prior period and re-estimate it on a schedule. Weeks with fewer than 30 bookings are labelled `thin`, not judged. The extract has no cancellation timestamps, so rates are by check-in week, not by the week the cancellation happened.

## 3. Scheduling and ownership

- Daily or weekly job: load -> `make quality sql monitor` -> alerts. Run on a scheduler of your choice (cron, GitHub Actions `schedule:`, Airflow); none is configured in this repo.
- Owners (to be assigned): data steward (DQ rules), analyst (weekly readout), pilot owner (guardrails), engineering (pipeline).
- Review the thresholds after the first full quarter of live data.

## 4. Optional dashboard

`src/staylens/dashboard/app.py` is a Streamlit explorer (filters by city, channel, lead time, month; rate with Wilson interval; thin-slice warnings). Install `requirements-dashboard.txt`, run `make quality`, then `make dashboard`. The aggregation logic is in `src/staylens/dashboard/kpis.py` and is unit-tested; the Streamlit page itself has not been launched in the build environment.
