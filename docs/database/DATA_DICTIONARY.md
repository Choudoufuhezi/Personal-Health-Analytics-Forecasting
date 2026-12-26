# Trajectory · Data dictionary

**v0.1.0 proposal** · [ERD](ERD.md) · [Transformation rules](../architecture/DATA_FLOW.md)

Revision 0004 adds [meal snapshots](#appmeals). Revision 0002 adds [daily nutrition](#appnutrition_daily). Revision 0001 implements the original tables in [SQLAlchemy Core](../../apps/backend/app/schema_v1.py). Cross-record forecast rules below describe future service validation. History triggers currently reject updates and deletes. A dedicated permanent erasure workflow has yet to be implemented.

## Analytical views

The [analytics guide](../analytics/ANALYTICS.md) defines the grains, units and null handling of the twelve dbt views. The [API models](../../apps/backend/app/analytics_models.py) define their public response fields. All views read the current committed state. Forecast snapshots are stored separately.

## Shared PostgreSQL conventions

- Fields are required unless marked `?`. Null means unavailable. Zero is a recorded value where allowed. All identifiers are UUIDs. Each table has `id uuid` as its primary key unless an alternate primary key is stated.
- Every table has `created_at timestamptz` set by the server. Mutable tables also have `updated_at timestamptz` maintained on each change. Use UTC instants, IANA zone names and local calendar dates. Reject non-finite numerics.
- All tables except `app.users` include `user_id uuid` referencing `app.users.id`. For each single-column parent key add a unique constraint on `(user_id, key)` where needed. Include `user_id` in every child foreign key and in scoped unique constraints below. A parent ID from another user must fail even if it exists.
- Use restrictive foreign keys. Ordinary edits append revisions. Explicit permanent erasure follows the [purge policy](../architecture/SYSTEM_DESIGN.md). Index referencing columns unless already covered by a leading index prefix.

## Identity and ingestion

### app.users

One local identity. Only the common ID and creation time are needed. Provision a separate identity in each database. No login credentials in this table.

### app.user_profiles

One mutable profile per user. Primary key `user_id`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| display_name | text? | Optional local label |
| timezone | text | Valid IANA name, default America/Vancouver |
| height_cm | numeric(6,2)? | Positive height in centimetres |
| hide_weight | boolean | Default false, suppress weight and BMI in the UI |

### app.data_sources

One mutable logical stream per user. Unique `(user_id, source_key)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| source_key | text | Stable nonempty stream key, independent of filename |
| kind | text | manual, csv, synthetic or google_health |
| priority | integer | Nonnegative, smaller wins for overlapping daily activity |
| label | text | Nonempty display name |

### raw.ingestion_runs

One mutable submission per source. Unique `(user_id, source_id, request_key)`. Also expose unique `(user_id, source_id, id)` for the child link.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| source_id | uuid | References app.data_sources |
| request_key | text | Client retry key for a form or digest of file bytes and import settings |
| status | text | running, complete, partial or failed |
| finished_at | timestamptz? | Present exactly for terminal states, at or after creation |

### raw.source_records

One immutable accepted revision. Unique `(user_id, source_id, kind, event_key, revision)`. Index `(user_id, created_at)` for historical reads.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| source_id, run_id | uuid each | Together with user_id reference raw.ingestion_runs by source and ID |
| kind | text | body, activity, meal, nutrition or sleep |
| event_key | text | Stable source event identifier, retained through edits |
| revision | integer | Starts at 1 and increments by one within an event |
| operation | text | upsert or delete |
| zone | text | IANA zone at capture, retained on corrections unless explicitly fixed |
| payload | jsonb? | Allowlisted original fields and units for an upsert, null for delete |
| quality | text | accepted or suspect. Exclude suspect rows from summaries and models |

### app.google_sync_state

One latest successful read per (user_id, source_id, stream). Streams are activity, sleep and weight (added in migration 0005). The weight stream publishes body records keyed by Google data point name. The composite foreign key (user_id, source_id, run_id) references raw.ingestion_runs. The account_digest binds the installation to the Google subject using a SHA-256 digest. Treat it as private. The local dates start_date and end_exclusive describe the last requested interval, including empty days. The credential lives separately in the encrypted account volume.

Google raw payloads store the source family and original daily rollups by metric or the complete reconciled sleep point including stages. Corrections retain earlier revisions. Activity is keyed by local date and sleep by dataPointName. An absent aggregate never clears an earlier field. Typed kcal and metres retain two decimals. Original values remain in JSON. For Google records active_seconds counts moderate plus vigorous minutes times 60. Light minutes remain in the payload.

### raw.quality_events

One immutable issue per submission, row and rule occurrence. Multiple issues can apply to a row.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| run_id | uuid | References raw.ingestion_runs |
| row_number | integer? | Positive CSV data row number, null for submission-level issues or forms |
| code | text | Stable rule name such as missing_unit or duplicate |
| severity | text | info, warning or error |
| field_name | text? | Allowlisted column name. Never copy a rejected value here |

## Typed observations

Each table below uses `record_id uuid` as its primary key referencing `raw.source_records.id`. These rows are immutable. The [ERD](ERD.md) specifies the child constraint.

### app.body_measurements

One measurement session per revision. Require at least one numeric measurement. Index `(user_id, measured_at)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| measured_at | timestamptz | Instant of measurement |
| weight_kg | numeric(7,3)? | Positive body weight in kg |
| body_fat_pct | numeric(5,2)? | Percentage from 0 through 100 |
| lean_mass_kg | numeric(7,3)? | Positive lean mass in kg |
| skeletal_muscle_kg | numeric(7,3)? | Positive skeletal muscle mass in kg, never inferred from lean mass |
| waist_cm | numeric(6,2)? | Positive circumference in cm |
| methods | jsonb | Exactly one entry per present metric, each measured, estimated or unknown |

### app.meals

One complete meal per upsert revision, independent of daily totals. The first raw meal record UUID as text is the stable event_key. Reuse that key and source for every correction and deletion. Each upsert must include its header, all items and any AI estimate in one transaction. A delete has only the raw revision. The source and capture zone live on raw.source_records. Use its created_at for historical cutoffs before ranking revisions. Do not infer availability from consumed_at.

| Column | Type | Rule |
| --- | --- | --- |
| record_id, user_id | uuid | Revision primary key and owner referencing raw.source_records |
| consumed_at | timestamptz | Finite instant of eating |
| local_date | date | Must match consumed_at in the revision zone |
| meal_type | text | breakfast, lunch, dinner, snack or other |
| item_count | integer | Positive number of confirmed items |
| has_ai | boolean | True requires exactly one estimation. Defaults to false |

### app.meal_items

One selected food per position in a revision. The composite primary key is (record_id, position). The owner and revision reference app.meals. Positions run from 1 to item_count without gaps.

| Column | Type | Rule |
| --- | --- | --- |
| food_name | text | Confirmed nonblank description |
| confirmed_weight_g | numeric(7,2) | 0.01 to 10000 edible grams |
| fdc_id?, retrieved_at? | bigint, timestamptz | Positive USDA ID and time of lookup, both absent for manual nutrient values |
| suggestion_index? | integer | Zero-based index into analysis.items, unique per revision. Omit for additions |
| energy_kcal_100g?, protein_g_100g?, carbohydrate_g_100g?, fat_g_100g? | numeric(12,6) | Frozen per-100-g snapshot. At least one nonnegative finite amount required |
| energy_kcal?, protein_g?, carbohydrate_g?, fat_g? | generated numeric | Snapshot times confirmed grams divided by 100. Preserve nulls and round after summing |

### raw.ai_estimations

One optional vision result per meal revision. The primary key record_id and owner user_id reference app.meals. Store provider, requested model (both nonblank text), model_version (nullable text), estimated_at (finite timestamptz) and analysis (JSONB). Preserve the validated items and uncertainties arrays, including original alternatives and gram ranges. Store no photos or credentials. Carry the original analysis forward when correcting a portion. A revised meal may link confirmed items to different suggestions.

### app.nutrition_daily

[Migration 0002](../../apps/backend/migrations/versions/0002_nutrition.py) adds one immutable row per nutrition upsert. The event key is the ISO local date. A partial unique index on raw.source_records prevents parallel nutrition streams for a single owner and date. A deferred trigger checks the child type and date. Deletions have no typed row.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| record_id, user_id | uuid each | Revision primary key and owner, jointly reference raw.source_records |
| created_at | timestamptz | Database insertion time |
| local_date | date | Day in the raw revision's capture zone |
| energy_intake_kcal | numeric(10,2)? | Total intake in kcal |
| protein_g, carbohydrate_g, fat_g | numeric(10,2)? each | Independent daily totals in grams |
| reported_expenditure_kcal | numeric(10,2)? | Fallback daily expenditure when activity lacks a total |

At least one amount is required. Amounts are finite and nonnegative. The daily mart derives the signed energy difference without storing a second copy.

### app.activity_daily

One source's totals for one local day. Use the ISO date as event key. Require at least one metric. Index `(user_id, local_date)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| local_date | date | Source reporting day |
| steps | integer? | Nonnegative count |
| distance_m | numeric(12,2)? | Nonnegative metres |
| active_seconds | integer? | Nonnegative, at most the actual local day length |
| energy_kcal | numeric(10,2)? | Nonnegative estimated total daily expenditure in kcal |

### app.sleep_sessions

One sleep interval, including naps. Index `(user_id, ended_at)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| started_at, ended_at | timestamptz each | End strictly after start |
| asleep_seconds | integer? | Nonnegative, at most elapsed seconds. Missing when only time in bed is known |

## Forecasting

The four tables below are append-only. Each run targets the daily median of measured body weight in kg.

### forecasting.forecast_runs

One attempt for one weight model and forecast origin. Revision 0008 adds a unique index on the owner and specification's save_key for live runs. Identical inputs, model, origin, zone and output reuse the first saved cutoff. A changed snapshot creates a new run. The JSON includes observed daily inputs and the full preview, including reasons for unavailable horizons. Only eligible horizons get point rows. Index `(user_id, cutoff_at)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| model_version | text | Immutable algorithm and code version identifier |
| cutoff_at | timestamptz | Latest information permitted, no later than creation |
| zone | text | Reporting zone frozen for the origin date |
| mode | text | live or backtest |
| status | text | ready or insufficient |
| specification | jsonb | Versioned parameters, requested horizons, feature values, daily aggregation version, assumptions, quality summary and limitations |
| reason | text? | Required for insufficient data, otherwise null |

Revision 0009 indexes live scheduled attempts uniquely by owner, local ISO date (`specification.scheduled_on`) and model version. Scheduled runs omit the manual save key. They record insufficient data explicitly and retain the first cutoff for each scheduled model, even when an input changes later.

### forecasting.changes

One mutable signal per owner. The primary key `user_id` references app.users. Database triggers advance `revision` (bigint) on source record inserts including tombstones, meal review inserts and profile time zone or weight visibility updates. Body revisions also advance `weight_revision` (bigint). A missing row means both counters are zero. The counters roll back with the write and contain no readings. Consumers compare versions, so a bulk import can trigger one refresh.

### forecasting.forecast_inputs

One selected body revision per run. Composite primary key `(run_id, record_id)`. Both UUIDs reference `forecasting.forecast_runs` and `app.body_measurements` respectively, with owner checks. Use the source revision to recover the measurement method and time.

### forecasting.forecast_points

One prediction per horizon per ready run. Unique `(user_id, run_id, horizon_days)`. Index `(user_id, target_date)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| run_id | uuid | References forecasting.forecast_runs |
| horizon_days | integer | One of 7, 14, 30, 90, 180, subject to eligibility |
| target_date | date | Local cutoff date plus horizon_days |
| predicted_kg | numeric(9,4) | Positive predicted daily weight |
| lower_kg, upper_kg | numeric(9,4)? each | Both absent or positive and ordered around predicted_kg |
| interval_level | numeric(5,4)? | Required exactly when bounds exist, strictly between 0 and 1 |

### forecasting.forecast_evaluations

One scoring snapshot per point and actual-data cutoff. Unique `(user_id, point_id, actual_as_of)`.

| Field | Type | Meaning and checks |
| --- | --- | --- |
| point_id | uuid | References forecasting.forecast_points |
| actual_as_of | timestamptz | Data snapshot after target day closes, no later than creation |
| actual_kg | numeric(9,4)? | Positive daily median, null if missing or later withdrawn |

Validate run status, inputs, target dates and scoring cutoffs in the same service transaction as the writes. Derive errors from the frozen prediction and actual. The latest null snapshot removes a point from current metrics without erasing earlier scores.

## app.meal_day_reviews

Migration 0006. Each review records an identity id, user_id (app.users), local_date, meal_ids (ordered UUIDs of current meal revisions), complete and created_at. The latest visible review for an owner and day applies only to the same set of meal IDs. [Logging rules](../analytics/IMPUTATION.md#meal-completeness).
