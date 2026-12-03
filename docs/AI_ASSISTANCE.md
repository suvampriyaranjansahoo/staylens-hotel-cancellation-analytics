# AI assistance log

How AI tooling was used on this project, and what was reviewed and corrected by hand.

**Role split:** I owned the analytical design (hypothesis framing, city-specific full-year P90/P10 cut-offs so Goa's monsoon and Manali's cold never share one threshold, 2 batched ERA5 calls, and cache fallback) and used AI strictly to accelerate initial boilerplate in `src/staylens/weather/impact.py` and `tests/test_weather_pipeline.py`.

**Fix 1 (Metric hygiene):** The AI draft hardcoded `11,661` as the denominator for "pp of platform rate"; I changed it to compute valid rows dynamically from the CSV so impact sizing stays reliable across any dataset refresh.

**Fix 2 (Decision safety):** Under weak/null effects, the AI's auto-insight logic printed misleading stakeholder output ("calendar explains 1419% of log-odds" and "-8 cancellations"); I rewrote it with conditional phrasing and 95% CI ranges for attributable cancellations.

**Fix 3 (API spec catch):** The example request I started from omitted `timezone`, which Open-Meteo requires with `daily` metrics; rather than copying it blindly, I caught the gap, added `timezone`, and locked it in with a unit test.

**Fix 4 (Resilience testing):** One AI-written test wrongly expected missing weather after a failed API refresh even though stale-cache fallback worked as designed; I corrected the test and added separate no-cache and all-cities-fail checks.

**Fix 5 (Executive polish):** AI-placed sample-size (`n`) labels overlapped confidence-interval whiskers in `results/weather/fig01_weather-vs-cancellations.png`; I repositioned them cleanly above the whiskers for stakeholder readability.

**Data governance:** Mock weather was kept strictly inside offline unit tests (isolated and labelled NOT REAL); `results/weather/` and `docs/WEATHER_INSIGHT.md` were generated solely from the real 2024 ERA5 pull (366 days/city, 0 missing, saved in `data/external/era5/`).

**Analyst sign-off:** I re-ran the pipeline from cache, reconciled every `WEATHER_INSIGHT.md` number against `results.csv` and `model_summary.csv`, and reported null results (in-season Goa rain `p = 0.24`, temperature, no-shows) honestly rather than letting AI over-claim causality.
