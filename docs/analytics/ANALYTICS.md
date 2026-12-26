# Health analytics · v0.0.3

[Setup](../development/SETUP.md) · [API contracts](../api/API_CONTRACTS.md) · [dbt project](../../analytics/dbt/dbt_project.yml)

## Try a query

Open the local [daily records](http://127.0.0.1:8000/api/v1/analytics/daily?start=2025-01-01&end=2025-01-07), [weight trends](http://127.0.0.1:8000/api/v1/analytics/body-trends?start=2025-01-01&end=2025-01-31), [weekly summaries](http://127.0.0.1:8000/api/v1/analytics/weekly) or [coverage report](http://127.0.0.1:8000/api/v1/analytics/quality).

All four GET endpoints accept optional `dataset` (demo by default, or personal), `start` and `end` (inclusive ISO calendar dates). Unknown datasets and reversed bounds return 422. Empty history returns an empty array. Access is local. The API exposes raw analytics to local callers. Apply the user's weight visibility preference when building dashboard views.

| GET under /api/v1/analytics | PostgreSQL view in analytics | Result |
| --- | --- | --- |
| /daily | mart_daily_features | Daily health values and provenance plus seven-day averages, counts and previous-day values |
| /body-trends | mart_body_trends | A day with rolling statistics, counts and exact-lag changes |
| /weekly | mart_weekly_summary | A Monday-based week with steps total, daily averages and observed day counts |
| /quality | mart_data_quality | Per-metric coverage, latest observation and missing intervals within the selected dates |

## Trace one weight through the code

Suppose Monday has measured weights of 80 and 82 kg, Tuesday is missing and Wednesday has 79 kg. These are fictional observations.

1. [Current records](../../analytics/dbt/models/staging/stg_current_records.sql) chooses the newest revision of each event before checking its status. [Body staging](../../analytics/dbt/models/staging/stg_body_measurements.sql) assigns the local measurement date.
2. [Daily body](../../analytics/dbt/models/intermediate/int_daily_body.sql) reduces Monday to a median of 81 kg. [The calendar](../../analytics/dbt/models/intermediate/int_date_spine.sql) supplies Tuesday even without a measurement.
3. [Daily health](../../analytics/dbt/models/marts/mart_daily_health.sql) joins by user and date, preserving Tuesday's null. [Body trends](../../analytics/dbt/models/marts/mart_body_trends.sql) reports a Wednesday seven-day mean of 80 kg across two days if the rest of the window is empty.
4. [The API](../../apps/backend/app/analytics.py) filters the result by date after the calculation. Requesting only Wednesday still includes Monday in the mean.

To follow the configuration, start with [project settings](../../analytics/dbt/dbt_project.yml) and [database targets](../../analytics/dbt/profiles.yml). Then compare [source tables](../../analytics/dbt/models/staging/sources.yml) with [model definitions and tests](../../analytics/dbt/models/schema.yml).

## Where each value comes from

```mermaid
flowchart TD
    R[raw.source_records] --> C[stg_current_records]
    S[app.data_sources] --> C
    C --> B[stg_body_measurements]
    C --> A[stg_activity_daily]
    C --> N[stg_nutrition_daily]
    N0[app.nutrition_daily] --> N
    C --> M[stg_meal_items]
    M0[app.meals] --> M
    M1[app.meal_items] --> M
    M --> IM[int_daily_meals]
    IM --> IN[int_daily_nutrition]
    N --> IN
    IN --> D
    IN --> H
    C --> L[stg_sleep_sessions]
    B0[app.body_measurements] --> B
    A0[app.activity_daily] --> A
    L0[app.sleep_sessions] --> L
    B --> IB[int_daily_body]
    A --> IA[int_daily_activity]
    L --> IL[int_daily_sleep]
    B --> D[int_date_spine]
    A --> D
    L --> D
    IB --> H[mart_daily_health]
    IA --> H
    IL --> H
    D --> H
    H --> F[mart_daily_features]
    H --> T[mart_body_trends]
    H --> W[mart_weekly_summary]
    H --> Q[mart_data_quality]
```

Staging and intermediate views live in the staging schema. The five mart views live in analytics. Alembic owns physical tables and schemas. The dbt project owns these views and their tests. Committed corrections flow into reads immediately. Build again after changing SQL or before starting a new installation.

## Coverage and missing intervals

`GET /api/v1/analytics/quality` intersects the inclusive requested dates with the observed calendar. Each metric includes expected, observed and missing day counts, coverage percentage, `last_observed`, `longest_gap_days` and chronological `gaps`. Each gap has inclusive ISO `start` and `end` dates and a `days` count. Filters apply before identifying runs, so a longer gap crossing a boundary is clipped. A recorded zero counts as present. The endpoint does not impute missing measurements.

A fully observed metric has an empty gap list and a longest gap of zero. A wholly absent metric within history has one gap covering the full interval and no last observation. A range outside history returns an empty list. The dashboard uses [provisional readiness checks](../development/DASHBOARD.md#forecast-readiness) on the daily records for the same interval.

## Daily features

The daily response adds three fields for each of `intake`, `expenditure`, `balance` (kcal), `steps`, `sleep` (hours) and `active_minutes`.

- `_ma_7d` averages available values from the selected date and the six preceding calendar days. An empty window returns null. An observed zero counts.
- `_observations_7d` counts observed days in that window, including dates before the requested display range. Balance requires complete intake and recorded expenditure on a day that has ended in the profile time zone. A single logged meal can count as an intake day even if other meals were omitted.
- `_lag_1d` gives the previous calendar day's value, including null for a gap.

For example, paired differences of -300 and 0 yield a balance average of -150 kcal/day with two paired days. Unpaired dates may still contribute to the two separate energy averages. A plotted average on a gap day is a summary of earlier observations.

These features reflect the latest revisions. A historical training or evaluation dataset must apply the forecast timestamp cutoff before selecting revisions and calculating windows.

## Interpretation

- **Revisions** — Rank all revisions by user, source, kind and event key, then keep the latest accepted upsert. A suspect correction or deletion suppresses the older value. These are current views. Do not use them to reconstruct what a historical forecaster knew.
- **Calendar** — Each user has a dense calendar from first through last eligible observation across all three streams. A deleted boundary record may shorten it. Dates outside this span are excluded from coverage. Empty days within it have null metrics and zero observation counts. No interpolation is applied.
- **Weight** — The daily median, mean, minimum and maximum use only measurements explicitly marked measured. For manual entry supply `"methods": {"weight_kg": "measured"}` when appropriate. In CSV, use `weight_kg_method`. Unknown and estimated weights remain in measurement history and contribute to other_weight_count. Body fat, lean mass, skeletal muscle and waist medians include all accepted methods and can include estimates. Use body_record_ids to trace methods.
- **Activity** — The lowest priority number wins. Break ties by source key, then record ID. Preserve the entire winning row including missing fields. A reported zero is observed. Convert metres to kilometres and seconds to minutes.
- **Sleep** — Assign each session to its local wake date. Sum recorded asleep seconds, including naps, then divide by 3,600. Missing duration or overlap makes the daily total null. Touching endpoints are allowed. Overlap across wake dates flags both. Session start and end timestamps retain the actual UTC instants.
- **Trends** — Use one median per calendar day. The 7, 14 and 30 day windows include the current day and skip nulls in their denominator. The first rows may have short histories. A rolling mean can exist on a missing day. Sample standard deviation requires two measured days. Changes require both endpoints exactly 7 or 30 days apart. Display filters apply after the windows, so a one-day query can use earlier data.
- **Weeks** — The API returns the full available weeks intersecting the requested dates. A Wednesday query can include the surrounding Monday through Sunday. first_date, last_date and calendar_days expose partial boundary weeks. Sums and averages skip missing values. No step observations yields a null total.
- **Coverage** — Each metric uses the same number of in-span calendar days as its denominator. Activity measures source row presence. Steps and energy have separate coverage. Sleep requires an unambiguous total. Weight requires a measured daily median. This report does not measure provider uptime, ingestion errors or clinical accuracy.

## Nutrition and energy balance

[Confirmed meals](../api/MEALS.md) and [daily reports](../api/NUTRITION.md) both extend the calendar. Views use the latest accepted upserts and each meal's stored local date. Edits can move a meal between days. Deletions remove its contribution. No scheduled rebuild is needed after a save.

For energy and each macro, sum the database-generated portion amounts before rounding to two decimals. If any portion lacks that field, the meal-based daily value is unknown. Explicit daily values override corresponding sums, including zero. Coverage cannot tell whether all meals were logged. missing_intake tests energy intake alone.

The daily response includes nutrition_record_id for the current daily report (including expenditure-only reports) and meal_record_ids for the meal revisions used. nutrition_source is meals for meal-based intake, mixed when meals fill gaps in explicit intake, or the daily source key when the report supplies all known values. A meal-only day retains its revision IDs even if all daily sums are unknown.

- **Daily** - energy_balance_kcal equals energy_intake_kcal minus energy_expenditure_kcal. An absent operand, a partial or unknown intake log, or a date on or after today in the profile time zone yields null. Complete intake comes from an explicit whole-day calorie value or confirmation of the current set of meal revisions. The selected activity total wins over a manually reported total. expenditure_origin is activity, nutrition or null.
- **Weekly** - avg_energy_kcal and energy_days still describe expenditure. avg_energy_intake_kcal, avg_protein_g, avg_carbohydrate_g and avg_fat_g use their own observed days. avg_energy_balance_kcal averages only eligible daily differences. Its denominator is balance_days. Subtracting two averages with different coverage would give a different answer.
- **Quality** - intake, protein, carbohydrate, fat and balance join the existing five metrics. Zero counts toward coverage. Missing values never count.

## Verification

On an untouched synthetic dataset for 2025, expect 365 days and 53 calendar weeks. Measured weight covers 312 days, sleep 340, and activity, steps and energy 360. Each nutrition field covers 332 days and balance covers 327. Coverage will change after demo edits. The personal database is never seeded with demo data.

```powershell
docker compose logs dbt
docker compose run --rm --build dbt
docker compose run --rm --build --no-deps test
```

The dbt service runs `dbt build` separately for demo and personal. Both targets use their own credentials and databases. Startup waits for both builds to succeed. To inspect a single target, run `docker compose run --rm --no-deps dbt dbt test --target demo` after startup. The [model definitions](../../analytics/dbt/models/schema.yml) and [SQL tests](../../analytics/dbt/tests) describe checks. [Integration tests](../../apps/backend/tests/test_analytics.py) exercise changes inside rolled-back transactions.

## Forecast inputs

The [imputation policy](IMPUTATION.md) documents the separate forecast feature endpoint, intake completeness, point-in-time filters and synthetic masking results. Existing daily values, moving windows and quality counts remain observation-based.
