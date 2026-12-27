# Direct weight-change regression

## Inspect the chart

The preview supplies both the baseline date and weight. If no eligible weight exists in the seven completed days before the origin, the chart shows the reason and training counts. A stale measurement or one taken on the origin date cannot supply a replacement baseline. Change controls and saving are unavailable in this state.

Choose **Demo → Trajectory**. The end of the selected history determines the preview origin (the next local calendar date). The history selector controls the visible dates. Training includes earlier Demo history. Choose Ridge or OLS and switch between weight, change in kg and percentage change. The historical line is the observed seven-day mean. Dots show daily measured medians. The vertical rule marks the origin. Dashed segments connect the baseline and available estimates as visual guides only.

Demo uses the latest revisions and assumes next-day availability. Its error bands rely on that assumption.

In signed-in **Personal > Trajectory**, the experimental preview uses the profile time zone and only completed days through yesterday. A live run includes backfills known at the start of the database transaction. For a custom end before yesterday, the cutoff is local midnight immediately after that date. History displayed today may include measurements imported after that cutoff and unavailable to that run. Personal omits error bands pending revision-aware calibration. Each horizon reports its own shortfall against 60 eligible training pairs. Hiding weight suppresses the chart and blocks the endpoint. Use **Save forecast** in Personal with a preset range when at least one horizon is available. This stores the selected model, completed daily inputs, measurement revisions and predictions locally. Custom dates and Demo have no save button. No intervention effects are estimated.

## Model definition

For an origin D, the history ends at D−1. Let B be the latest measured median within those seven completed days, observed on date b. Each model predicts a change from B for one horizon h. A historical training row is usable only if its target D+h is closed and measured. The target is the median on that exact date minus B. At inference:

- Predicted kg = B + predicted change.
- Change in kg = displayed weight − B.
- Percentage change = 100 × change / B.

The target is relative to the forecast origin even when b is older than yesterday. The interface displays b. No interpolated weight enters any feature or label.

[Feature construction and fitting](../../apps/backend/app/forecasting/regression.py) use eight predictors in this order.

| Input | Construction |
| --- | --- |
| Weight | B in kg |
| Seven-day weight change | B minus the measured median on b−7. Missing either endpoint prevents prediction |
| Intake | Mean kcal across complete logged days only |
| Expenditure | Mean total daily kcal |
| Steps | Mean daily steps |
| Sleep | Mean hours per day |
| Active minutes | Mean daily minutes |
| Logging completion | Complete intake days divided by seven |

Each mean needs at least four usable daily values from D−7 through D−1. A zero counts. The preview uses only observed inputs. In the comparison, policy variants also accept [short-gap estimates](IMPUTATION.md) for expenditure, steps, sleep and active minutes. Intake and weight stay observed. We omit energy balance to avoid redundant features. Regression needs 60 training pairs per horizon. The Coverage page's five-input count is only a preliminary data screen.

### Estimation and diagnostics

Fit a fresh regression per horizon. Standardize each column with training means and population standard deviations. Constant columns contribute zero. Center the change target and leave the intercept unpenalized. For standardized design Z and centered target y, minimize

$$
\lVert y-Z\beta\rVert_2^2+\lambda\lVert\beta\rVert_2^2.
$$

NumPy SVD computes minimum-norm OLS at λ = 0 and Ridge at λ = 1. Both are fixed defaults. No hyperparameters were selected from test errors. With singular value s, the coefficient multiplier is s/(s²+λ) above the numerical rank cutoff. The API returns design rank, condition number (null for rank deficiency), standardized coefficients and training residual RMSE. These coefficients describe associations. Synthetic activity and expenditure are generated from steps, so coefficient interpretations are particularly unstable. Training error is separate from held-out performance.

### Exploratory error band

For each horizon, [the preview](../../apps/backend/app/forecasting/preview.py) replays earlier eligible origins with only labels whose target preceded each origin. A band appears after at least 30 such errors. Its radius is the empirical 90th percentile of their absolute errors using the higher order statistic. It is centered on the current point and transformed along with the chart. This is a historical error reference. Overlapping targets and temporal drift preclude assuming calibrated 90% future coverage.

## Seven-model comparison

Run from the repository root:

```sh
docker compose run --rm --build --no-deps test python -m app.forecasting.comparison
```

The [comparison](../../apps/backend/app/forecasting/comparison.py) uses the 2025 generator for weight, activity, sleep and nutrition. It assumes each day is available by the following midnight. Prefix features are causal. All seven methods use the same origins and targets within each horizon. The runner requests one horizon at a time, so a lack of 90-day labels cannot suppress a 7-day estimate. The earlier [three-model comparison](BACKTESTING.md) uses a different intersection of scored origins. Scores across the two tables are not directly comparable.

| Days | Model | Scored | Matched | MAE kg | RMSE kg | Bias kg | Skill |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 7 | naive | 306 | 61 | 0.4974 | 0.6092 | -0.0118 | 0.0% |
| 7 | moving_average | 101 | 61 | 0.4138 | 0.5172 | 0.0409 | 16.8% |
| 7 | ses | 293 | 61 | 0.4232 | 0.5194 | 0.0305 | 14.9% |
| 7 | ols | 186 | 61 | 0.4148 | 0.5236 | 0.0940 | 16.6% |
| 7 | ols_policy | 191 | 61 | 0.4067 | 0.5157 | 0.0670 | 18.2% |
| 7 | ridge | 186 | 61 | 0.4669 | 0.5728 | 0.0668 | 6.1% |
| 7 | ridge_policy | 191 | 61 | 0.4712 | 0.5739 | 0.0476 | 5.3% |
| 14 | naive | 299 | 61 | 0.5661 | 0.6712 | 0.0257 | 0.0% |
| 14 | moving_average | 102 | 61 | 0.5234 | 0.6161 | 0.0204 | 7.5% |
| 14 | ses | 287 | 61 | 0.5198 | 0.6095 | 0.0176 | 8.2% |
| 14 | ols | 175 | 61 | 0.5985 | 0.7231 | -0.0367 | -5.7% |
| 14 | ols_policy | 180 | 61 | 0.6121 | 0.7336 | -0.0460 | -8.1% |
| 14 | ridge | 175 | 61 | 0.6199 | 0.7312 | -0.0491 | -9.5% |
| 14 | ridge_policy | 180 | 61 | 0.6147 | 0.7298 | -0.0460 | -8.6% |
| 30 | naive | 286 | 58 | 0.9214 | 1.0808 | 0.0583 | 0.0% |
| 30 | moving_average | 101 | 58 | 0.9193 | 1.0497 | 0.0440 | 0.2% |
| 30 | ses | 274 | 58 | 0.9177 | 1.0487 | 0.0437 | 0.4% |
| 30 | ols | 152 | 58 | 0.9476 | 1.1073 | 0.0981 | -2.8% |
| 30 | ols_policy | 156 | 58 | 0.9721 | 1.1283 | 0.0910 | -5.5% |
| 30 | ridge | 152 | 58 | 1.0108 | 1.1692 | 0.1326 | -9.7% |
| 30 | ridge_policy | 156 | 58 | 1.0151 | 1.1758 | 0.1346 | -10.2% |
| 90 | naive | 233 | 28 | 1.9521 | 2.2016 | 1.3179 | 0.0% |
| 90 | moving_average | 90 | 28 | 1.8790 | 2.1260 | 1.3475 | 3.7% |
| 90 | ses | 220 | 28 | 1.9027 | 2.1426 | 1.3380 | 2.5% |
| 90 | ols | 68 | 28 | 1.5662 | 1.7205 | 1.5662 | 19.8% |
| 90 | ols_policy | 68 | 28 | 1.5861 | 1.7285 | 1.5861 | 18.7% |
| 90 | ridge | 68 | 28 | 1.4824 | 1.6226 | 1.4799 | 24.1% |
| 90 | ridge_policy | 68 | 28 | 1.4832 | 1.6186 | 1.4811 | 24.0% |

Matched metrics use the seven-way intersection. Skill compares MAE to naive on that intersection. Short-term improvements from imputation vary by horizon. Only 28 origins are shared at 90 days, with substantial overlap. The synthetic generator does not encode causal effects of eating or exercise on weight. These comparisons cannot support personal recommendations, intervention effects or automatic model selection.
