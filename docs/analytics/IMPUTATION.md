# Missing data and imputation strategies

Milestone 2.2 · Policy v1

A forecast can use a short estimate without changing the user's record. The dashboard, coverage, training labels and accuracy checks retain measured values. Only the separate forecast feature response exposes candidate values. Thresholds are provisional and can be tested against the no-fill baseline.

## How a day becomes a feature

1. For a historical replay, specify both a timezone-aware knowledge timestamp and the last completed local date. The API sets a transaction-local PostgreSQL cutoff. [Source revisions](../../analytics/dbt/models/staging/stg_current_records.sql) and meal reviews are filtered by creation time **before** picking the latest revision. An eligible deletion still suppresses its predecessor. Availability uses stored creation time as a proxy for visibility. Source priorities are current configuration.
2. dbt builds the dense per-owner calendar in [mart_forecast_inputs](../../analytics/dbt/models/marts/mart_forecast_inputs.sql). The range runs from first to last eligible observation across streams. No dates are invented beyond this span.
3. The [Python policy](../../apps/backend/app/imputation.py) reads all dates through the requested end, builds features, then trims the start. A short display range retains earlier context. Keeping the policy in Python lets masking experiments reuse the same code.
4. A forecast consumer uses the signal's `value` and flags. Train and score weight **only** against measured `weight.observed`. Compare with the no-fill baseline on identical target dates.

Example replay for a Vancouver day, assuming that day's records had arrived by the cutoff:

```http
GET /api/v1/analytics/forecast-features?dataset=demo&start=2025-12-01&end=2025-12-30&cutoff_at=2025-12-31T08:00:00Z
```

Omitting the cutoff uses latest revisions. A cutoff before demo seed insertion yields no rows even for older measurement dates. Use latest revisions for the static synthetic experiment below. A local end date alone cannot prevent late edits leaking into historical training.

## Rules by signal

| Signal | Candidate when missing | Limits |
| --- | --- | --- |
| Measured weight | Leave null | Optional retrospective interpolation in a separate field only |
| Steps, active minutes, expenditure | Median of the previous seven calendar days | At least four observed values for that signal |
| Sleep duration | Median at offsets 7, 14, 21 and 28 days | At least three peers, otherwise use the seven-day rule. Overlapping or incomplete sessions stay null |
| Intake | Leave null | Only complete days contribute to forecast intake |
| Balance | Complete intake minus available expenditure | Flag when expenditure is estimated. Leave null if either input is unavailable |

For online estimates, only the first two consecutive missing days after a measurement qualify. On day three, leave the value null. We never look ahead to decide whether a gap will eventually be longer. Estimates never enter a later median. Explicit zero is observed. No cross-filling between activity and expenditure.

With `retrospective=true`, two observed weights can bound one or two missing days. For 100, null, null, 97 kg the display estimates are 99 and 98 kg. They appear only in `retrospective_weight_kg` on gap days. Leading, trailing and longer gaps stay empty. Neither weight inputs nor targets change.

### Reading the response

Each signal contains `observed`, `value`, `is_missing`, `is_imputed`, `method`, `reason`, `days_since_observed`, `missing_streak` and `observations_7d`. The observation count includes today. The estimator looks strictly backwards. Before the first reading, age is null and the streak counts days from the calendar start. An incomplete intake can have an observed amount and a null forecast value.

The 7- and 30-day logging completion rates are fractions over calendar days available in the window, including today. `regression_eligible` checks same-day measured weight, complete intake, available expenditure, steps and sleep after optional filling. Coverage shows this candidate count separately. The provisional 60-day regression minimum counts only observed inputs with complete intake.

## Meal completeness

In Personal → Overview → Meals, select a date, check the logged total, then choose **Mark day complete** after logging all food and drinks. **Reopen day** withdraws confirmation. This is a self-report of logging completeness, not a guarantee of nutrient accuracy.

| Status | Meaning |
| --- | --- |
| complete | A whole-day calorie report, including zero, or the current set of calorie-bearing meal revisions confirmed by the owner |
| partial | Meal calories are known but the current set has no matching confirmation |
| unknown | Meals exist but at least one portion lacks calories and no daily calorie override exists |
| missing | Neither a daily calorie total nor any meals |

Daily calorie overrides take precedence even if meals supply other nutrients. A report of expenditure or macros alone does not confirm intake. Partial sums remain visible in charts. They cannot supply a forecast balance or a dashboard balance. Dashboard balance requires a closed local day and recorded expenditure. The forecast-features endpoint also excludes open days from balance and regression eligibility. Its separate imputation policy can supply flagged expenditure estimates on closed days.

`GET /api/v1/nutrition/{day}/review?dataset=personal` returns the meal revision IDs, review ID, kcal and completion flag. Send the IDs and desired `complete` flag back via PUT. Reload on 409. A day without reviewable meal calories returns 404. Reviews are append-only and match the exact ordered set of meal revisions. An added, moved or edited meal changes this set. Restoring the exact former set can restore a matching confirmation.

## Validation and limitations

Run after migrations and dbt build with an untouched Demo dataset:

```powershell
docker compose run --rm --build --no-deps test python -m app.imputation_benchmark
```

The [benchmark](../../apps/backend/app/imputation_benchmark.py) masks one signal at a time on the fixed synthetic 2025 calendar. Seed 22, random dates, three-day blocks and weekends, requested rates 10%, 20% and 30%. Weekend counts are capped at available weekend observations. Six strategies (none, forward, mean, median, weekday and policy) yield 216 CSV rows. Bias is estimate minus observation. MAE, RMSE and bias only score filled gaps, so compare fill counts too. Empty error cells mean no estimates.

The diagnostic fits next-day measured weight change against one feature using expanding past pairs. Until 30 usable training pairs, or with missing or constant inputs, it predicts unchanged weight. Each prediction precedes adding its outcome to training. This checks downstream sensitivity on fixed synthetic data. It does not validate a deployed multivariate model or reconstruct real-time ingestion.

### Demo results for 20% random masking

| Metric | Filled / hidden | Fill MAE | RMSE | Bias | Next-day MAE kg, no fill → policy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Steps | 68 / 72 | 2035.78 | 2475.37 | +490.44 | 0.4380 → 0.4412 |
| Active minutes | 68 / 72 | 11.31 | 13.75 | +2.73 | 0.4380 → 0.4412 |
| Sleep hours | 63 / 68 | 0.91 | 1.07 | +0.11 | 0.4383 → 0.4401 |
| Expenditure kcal | 68 / 72 | 101.80 | 123.78 | +24.48 | 0.4380 → 0.4412 |

All comparisons use 265 measured pairs. More usable inputs did not improve this diagnostic. Keep estimates optional. Random masking cannot determine why someone missed a meal or stopped weighing themselves. Test informative missingness separately before interpreting adherence as a predictor. Never infer overeating from a missing log.
