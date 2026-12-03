# Weather and cancellation analysis

## Finding

In the supplied 2024 booking extract, heavy-rain check-in days in Goa and Manali had a higher pooled cancellation rate than other check-in days. The observed risk difference was **+14.4 percentage points**. The 5,000-replicate bootstrap that resamples whole check-in dates produced a 95% interval of **+5.8 to +22.9 percentage points** (645 distinct check-in-date clusters; 1,561 matched bookings). The association remained positive under this date-level resampling procedure.

## Interpretation limits

This is an observational association, not evidence that rainfall caused guests to cancel. Weather exposure is ERA5 daily precipitation on the check-in date, not the weather forecast available when a guest made the cancellation decision. Only Goa and Manali are covered, and residual confounding remains possible. The within-Goa June–August comparison is not statistically distinguishable from zero. Do not claim that rainfall explains the Goa seasonal cancellation pattern.

## Reproduction

Run `make weather` from the repository root. The committed ERA5 responses in `data/external/era5/` support repeatable analysis without a live API request when used as the cache source. The generated numerical outputs are written to `results/weather/`.
