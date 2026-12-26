# Walk-forward weight evaluation

## Reproduce the synthetic experiment

Run from the repository root with Compose configured. The command builds the test image and prints JSON. It needs no running database or provider credentials.

```sh
docker compose run --rm --build --no-deps test python -m app.forecasting.demo
```

[The demo](../../apps/backend/app/forecasting/demo.py) uses the fixed 2025 generator in America/Vancouver. This event-time simulation assumes each measured weight was available by the next local midnight. A real seed import happens later. The demo deliberately avoids treating its insertion timestamp as a year of live usage. Only weight is simulated, with no personal data.

## Protocol

[walk_forward](../../apps/backend/app/forecasting/backtest.py) advances one local calendar day per round, including weekends, from the first through the last requested origin. Each origin D receives the complete available history through D−1. Recompute the level from this expanding history. A seven-day point targets D+7, never the seventh available reading. The forecast origin is independent of the last weigh-in.

Use `replay(conn, dataset, start, end, actual_as_of, candidates)` with a consistent transaction and a backtest ForecastRequest for revision-aware experiments. It loads a separate snapshot at each local midnight and a later scoring snapshot at the requested knowledge timestamp. Newly imported older events are invisible before import. The forecast loader regroups measured weight using the same frozen zone for both inputs and outcomes. The model only receives the earlier snapshot. The returned trials and scores are in memory. These trials remain separate from the live [scheduled forecasts and target observations](FORECASTING.md#daily-schedule).

A trial is **insufficient** when the model abstains. Otherwise it is **pending** until the target day ends, **missing_target** if the closed day has no measured median, or **scored** when that exact median exists. No target substitution or interpolation is permitted. The four counts sum to the number of origins for each model and horizon.

## Models

All three benchmarks give a constant level at every requested horizon. They use measured daily medians only and have no estimates of future behaviour.

- [Naive](FORECASTING.md#naive-forecast) carries the last measured daily median forward for an origin with a reading in the preceding seven days.
- [Moving average](../../apps/backend/app/forecasting/baselines.py) uses the arithmetic mean of the seven preceding calendar days. All seven days require measured medians, even when a descriptive chart can show a partial mean.
- Simple exponential smoothing initializes the level with the first measured median. Each later observation updates it using $L_t = \alpha w_t + (1-\alpha)L_{t-1}$. Missing days skip the update. At least 14 measured days and one in the preceding seven are required. The demonstration fixes $\alpha = 0.3$ before scoring. The configurable range is $(0,1]$. No tuning or trend component is included.

## Reading the report

For signed error $e = predicted - actual$, MAE averages absolute error, RMSE takes the square root of average squared error, and bias averages signed error. All are kilograms. Positive bias indicates overprediction. Empty samples have null metrics.

`available` uses each model's own scored trials. `matched` uses the intersection of scored origins across **all** included models at the same horizon. Skill is $1 - MAE_{model}/MAE_{naive}$ on that intersection. It is null if the intersection is empty or naive MAE is zero. Adding a restrictive model can shrink this intersection. Inspect the sample sizes and rerun with a smaller candidate set for pairwise comparisons.

## Fixed 2025 demo results

365 origins, four horizons, three models and 4,380 trial slots. Actuals were frozen at January 1, 2026 local midnight. Errors and skill below use only matched samples.

| Days | Model | Available | Matched | MAE kg | RMSE kg | Bias kg | Skill |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 7 | naive | 306 | 97 | 0.4865 | 0.5996 | 0.0758 | 0.00% |
| 7 | moving_average | 101 | 97 | 0.4130 | 0.5203 | 0.1329 | 15.11% |
| 7 | ses | 293 | 97 | 0.4227 | 0.5246 | 0.1267 | 13.12% |
| 14 | naive | 299 | 96 | 0.6425 | 0.7678 | 0.1985 | 0.00% |
| 14 | moving_average | 102 | 96 | 0.6064 | 0.7199 | 0.2193 | 5.61% |
| 14 | ses | 287 | 96 | 0.6014 | 0.7186 | 0.2180 | 6.40% |
| 30 | naive | 286 | 96 | 0.9540 | 1.1154 | 0.2900 | 0.00% |
| 30 | moving_average | 101 | 96 | 0.9410 | 1.0847 | 0.2916 | 1.36% |
| 30 | ses | 274 | 96 | 0.9382 | 1.0859 | 0.2945 | 1.65% |
| 90 | naive | 233 | 84 | 1.3896 | 1.6728 | 0.6801 | 0.00% |
| 90 | moving_average | 90 | 84 | 1.3663 | 1.6238 | 0.6976 | 1.68% |
| 90 | ses | 220 | 84 | 1.3738 | 1.6359 | 0.6986 | 1.14% |

The seven-day average improved matched seven-day MAE by about 15%, but it scored only 101 origins versus 306 for naive. All three models overpredicted on average at 90 days. Overlapping horizons create correlated errors. The synthetic run cannot establish personal performance or a reliable winner. Keep hyperparameter tuning separate from final evaluation. See [the seven-model comparison](REGRESSION.md#seven-model-comparison) for behaviour features with and without imputation.
