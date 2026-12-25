# Trajectory · Data flow

**v0.1.0 proposal** · [System design](SYSTEM_DESIGN.md) · [Data dictionary](../database/DATA_DICTIONARY.md)

[Google Health](../integrations/GOOGLE_HEALTH.md) imports on demand into Personal. The reader fetches activity rollups and sleep sessions for completed days. A single transaction publishes daily activity revisions, sleep session revisions and per-stream checkpoints. The dashboard refreshes Personal queries after success. See [input sources](../integrations/INPUT_SOURCES.md) for other adapters.

## Daily nutrition

The [daily totals endpoint](../api/NUTRITION.md) writes a raw revision and typed nutrition row together. The current daily row feeds both the calendar and the daily mart. The mart selects the expenditure source before computing the daily difference. Only dates with both inputs contribute to weekly balance.

## Accepting a measurement

1. Choose the dataset, user and logical source. Claim the ingestion request key. A retry returns the existing result. A running request reports its current status. Allow a failed request to restart only after rolling back its uncommitted work.
2. Parse each form or CSV row. Require units and a known timezone for local times. Convert to canonical units before comparison. Reject nonexistent local times and request an explicit offset for ambiguous times. Store UTC instants and preserve the zone. Never invent missing values.
3. Prefer a stable source event ID. Generate a UUID for a new manual session. For CSV without IDs, use the kind and canonical event time (activity uses its local date, sleep uses start time). Flag collisions for review when distinct events share that key.
4. Serialize edits for the same owner, source, kind and event key. Skip identical reimports. A different value for an existing key needs explicit correction with the expected latest revision. Reject stale edits and never silently revive a deleted event. Keep corrections under the original key even when the time changes.
5. Commit accepted revisions, typed observations, issue codes and final run status together. Invalid rows produce issues without storing rejected payloads. Mark mixed results partial. Roll back on unexpected failure and mark the request failed separately.

## From revisions to charts

Current views are implemented in the [dbt project](../../analytics/dbt/models). See [lineage and metric definitions](../analytics/ANALYTICS.md). The [forecast loader](../analytics/FORECASTING.md) applies a historical cutoff to daily inputs and regroups measured weights in the run zone. For backtests, first restrict revisions to those available by the cutoff, then rank revisions and exclude deleted or suspect rows. Preserve exact input IDs.

| View | Purpose |
| --- | --- |
| staging.stg_current_records | Latest eligible revision per user, source, kind and event key |
| staging.stg_body_measurements, staging.stg_activity_daily, staging.stg_nutrition_daily, staging.stg_sleep_sessions | Typed observations, source identity and local dates |
| staging.int_daily_body, staging.int_daily_activity, staging.int_daily_sleep | Daily aggregation, source selection and overlap checks |
| staging.int_date_spine | All dates within each user's observed range |
| analytics.mart_daily_health | One row per user per day, with contributing IDs and missing indicators |
| analytics.mart_body_trends | Rolling calendar statistics and exact-lag changes |
| analytics.mart_weekly_summary | Weekly averages, observed counts and total steps |
| analytics.mart_data_quality | One row per user, day and metric for range-specific coverage |

Use the capture zone for historical chart dates. For prediction and scoring, regroup body instants in the run's frozen zone using the same median rule. Local days run from midnight to the next midnight and can span 23 or 25 hours. A profile zone change must preserve existing forecast dates.

Compute the displayed BMI from weight in kg divided by current profile height in metres squared. Hide it if either input is missing or weight is hidden. Label the height assumption. Do not store BMI as a measured observation. For rolling means, use calendar windows, average available daily values and show the observed-day count alongside the window length.

## From daily weights to forecasts

- Start with the last measured daily median and a trailing seven-calendar-day mean. Use complete local days before the origin date. Version minimum coverage, recency and supported horizon rules with the model. Keep saved personal forecasts disabled pending validation. The signed-in read-only preview returns a reason and null predictions for ineligible horizons.
- For walk-forward testing, advance the cutoff chronologically and reconstruct each information set separately. Historical rows imported today were unavailable yesterday. Label any event-time-only retrospective study separately and exclude it from live performance. Generate synthetic histories with simulated availability times for reproducible tests.
- Compare models on matching origins and target dates. Save the specification and input links before returning predictions. Use only supported horizons. Leave intervals absent until their estimation method is justified.
- After a target day closes, evaluate against its daily measured median. A missing day stays unscored. Never substitute a nearby date. Append a new evaluation after corrections. Select the latest snapshot per point **before** excluding null actuals. Keep pending points separate from closed days with missing observations.
- For error `e = predicted_kg - actual_kg`, report `mean(abs(e))`, `sqrt(mean(e²))` and `mean(e)` in kg. Coverage is the fraction of scored points with bounds that contain the actual, including endpoints. Show the denominator. Empty samples yield null metrics.

## Acceptance cases

| Input or action | Expected outcome |
| --- | --- |
| Import the same CSV twice, then reorder its rows and reimport | One copy of each logical event. A changed file may create a new run. |
| Edit a weight from another user's source | Composite ownership check rejects the write. |
| Record 80 and 82 kg on one day, then skip a day | Daily median 81 kg followed by a gap. |
| Two sources report 4,000 and 4,500 steps | The priority winner supplies the total. Never display 8,500. |
| Sleep crosses midnight and a clock change | Use elapsed UTC time and assign the session to its local wake date. |
| Delete or correct a forecast input | Current views update. Saved input links and predictions stay unchanged. |
| Withdraw the only actual after scoring | A new null evaluation removes that point from current accuracy metrics. |
| Switch to personal mode during a demo request | Late demo responses never populate the personal dashboard. |
