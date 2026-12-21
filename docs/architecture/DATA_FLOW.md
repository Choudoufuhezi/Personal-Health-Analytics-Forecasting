# Trajectory · Data flow

**v0.1.0 proposal** · [System design](SYSTEM_DESIGN.md) · [Data dictionary](../database/DATA_DICTIONARY.md)

For future adapters, see [input sources](../integrations/INPUT_SOURCES.md) and the [Google Health mapping](../integrations/GOOGLE_HEALTH.md). A Google activity import must combine separate metric responses before publishing one daily revision. Preserve each field's source and distinguish missing values from failed reads.

## Accepting a measurement

1. Choose the dataset, user and logical source. Claim the ingestion request key. A retry returns the existing result. A running request reports its current status. Allow a failed request to restart only after rolling back its uncommitted work.
2. Parse each form or CSV row. Require units and a known timezone for local times. Convert to canonical units before comparison. Reject nonexistent local times and request an explicit offset for ambiguous times. Store UTC instants and preserve the zone. Never invent missing values.
3. Prefer a stable source event ID. Generate a UUID for a new manual session. For CSV without IDs, use the kind and canonical event time (activity uses its local date, sleep uses start time). Flag collisions for review when distinct events share that key.
4. Serialize edits for the same owner, source, kind and event key. Skip identical reimports. A different value for an existing key needs explicit correction with the expected latest revision. Reject stale edits and never silently revive a deleted event. Keep corrections under the original key even when the time changes.
5. Commit accepted revisions, typed observations, issue codes and final run status together. Invalid rows produce issues without storing rejected payloads. Mark mixed results partial. Roll back on unexpected failure and mark the request failed separately.

## From revisions to charts

Use the same dbt SQL logic for the current view and parameterized historical queries. For a historical cutoff first restrict revisions to those available by that instant, then choose the highest revision per logical event. Only then remove deletions and suspect rows and apply event-time limits. This order prevents old values from resurfacing. Use a consistent database snapshot and preserve the exact selected input IDs for live runs.

| Proposed view | Grain and output |
| --- | --- |
| `staging.current_records` | Latest eligible revision per user, source, kind and event key. Expose record ID, source, zone and availability time. |
| `analytics.daily_body` | One user and local measurement date. Median of accepted measured weights in kg, count and contributing record IDs. Show estimated or unknown values separately in history. |
| `analytics.daily_activity` | One user and source-local date. Select one whole row by ascending source priority then stable source key. Retain the selected ID. Leave missing fields null. |
| `analytics.daily_sleep` | One user and wake date in the recorded zone. Sum known asleep seconds for non-overlapping sessions. Flag overlaps or incomplete sessions and withhold ambiguous totals. Keep contributing IDs. |
| `analytics.daily_health` | One user and date from a calendar series spanning the reporting window. Left join each daily view, retaining nulls, counts and coverage flags. |
| `analytics.forecast_performance` | One user, mode, model version and horizon per reporting window. Include scored count, missing count, MAE, RMSE, mean error and interval coverage by nominal level. |

Use the capture zone for historical chart dates. For prediction and scoring, regroup body instants in the run's frozen zone using the same median rule. Local days run from midnight to the next midnight and can span 23 or 25 hours. A profile zone change must preserve existing forecast dates.

Compute the displayed BMI from weight in kg divided by current profile height in metres squared. Hide it if either input is missing or weight is hidden. Label the height assumption. Do not store BMI as a measured observation. For rolling means, use calendar windows, average available daily values and show the observed-day count alongside the window length.

## From daily weights to forecasts

- Start with the last measured daily median and a trailing seven-calendar-day mean. Use complete local days before the origin date. Version minimum coverage, recency and supported horizon rules with the model. Until those rules are validated, keep personal forecasts disabled. An ineligible attempt records the reason and returns no points.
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
