# Trajectory · Entity relationships

**v0.1.0 proposal** · [Field definitions](DATA_DICTIONARY.md) · [System design](../architecture/SYSTEM_DESIGN.md)

[Migration 0006](../../apps/backend/migrations/versions/0006_logging.py) adds meal-day reviews for a total of 19 tables. [Migration 0005](../../apps/backend/migrations/versions/0005_weight_sync.py) adds weight to the allowed sync streams without adding a table. [Migration 0004](../../apps/backend/migrations/versions/0004_meals.py) adds three [meal tables](DATA_DICTIONARY.md#appmeals) for a total of 18. [Migration 0003](../../apps/backend/migrations/versions/0003_google_sync.py) adds Google sync checkpoints, bringing the project to 15 tables. [Migration 0002](../../apps/backend/migrations/versions/0002_nutrition.py) adds daily nutrition for a total of 14 tables across five project schemas. The original 13 tables are implemented in [migration 0001](../../apps/backend/migrations/versions/0001_foundation.py) using the [SQLAlchemy definitions](../../apps/backend/app/schema_v1.py). The [measurement API](../api/BODY_MEASUREMENTS.md) uses the first revision's UUID as the permanent event ID. Forecast computation is planned.

The first question this model must answer is simple. If I correct yesterday's weight today, can I still see what the model knew yesterday? Each correction creates a new source revision. Predictions and later scores keep their own history.

## From a record to a measurement

The diagram shows physical relationships and selected keys. Table names omit schema prefixes. Every link between user-owned rows also checks the owner. The dictionary specifies the complete composite keys.

```mermaid
erDiagram
    users ||--o{ meal_day_reviews : confirms
    users ||--o| user_profiles : configures
    users ||--o{ data_sources : owns
    data_sources ||--o{ ingestion_runs : receives
    ingestion_runs ||--o{ google_sync_state : checkpoints
    google_sync_state {
        uuid user_id PK,FK
        uuid source_id PK,FK
        text stream PK
        uuid run_id FK
        date start_date
        date end_exclusive
    }
    ingestion_runs ||--o{ source_records : accepts
    ingestion_runs ||--o{ quality_events : reports
    source_records ||--o| body_measurements : describes
    source_records ||--o| activity_daily : describes
    source_records ||--o| nutrition_daily : describes
    source_records ||--o| meals : snapshots
    meals ||--|{ meal_items : contains
    meals ||--o| ai_estimations : preserves
    meals {
        uuid record_id PK,FK
        uuid user_id FK
        timestamptz consumed_at
        date local_date
        text meal_type
        int item_count
        boolean has_ai
    }
    meal_items {
        uuid record_id PK,FK
        int position PK
        uuid user_id FK
        text food_name
        numeric confirmed_weight_g
        bigint fdc_id
        int suggestion_index
    }
    ai_estimations {
        uuid record_id PK,FK
        uuid user_id FK
        text provider
        text model
        jsonb specification
        text zone
        text model_version
        jsonb analysis
    }
    source_records ||--o| sleep_sessions : describes

    users {
        uuid id PK
    }
    user_profiles {
        uuid user_id PK,FK
        text timezone
        numeric height_cm
    }
    data_sources {
        uuid id PK
        uuid user_id FK
        text source_key
    }
    ingestion_runs {
        uuid id PK
        uuid source_id FK
        text request_key
    }
    source_records {
        uuid id PK
        uuid run_id FK
        text event_key
        int revision
        text operation
    }
    quality_events {
        uuid id PK
        uuid run_id FK
        text code
    }
    body_measurements {
        uuid record_id PK,FK
        timestamptz measured_at
        numeric weight_kg
    }
    nutrition_daily {
        uuid record_id PK,FK
        uuid user_id FK
        date local_date
        numeric energy_intake_kcal
        numeric protein_g
        numeric carbohydrate_g
        numeric fat_g
        numeric reported_expenditure_kcal
    }
    activity_daily {
        uuid record_id PK,FK
        date local_date
        int steps
    }
    sleep_sessions {
        uuid record_id PK,FK
        timestamptz started_at
        timestamptz ended_at
    }
```

A source record describes **one revision of one event**. An upsert has exactly one typed child matching its kind. A deletion has none. The optional child links alone cannot enforce this rule. Check it at transaction commit with a deferred constraint trigger. A failed CSV row can generate a quality event without a source record.

## From a forecast to a score

```mermaid
erDiagram
    users ||--o| changes : signals
    changes {
        uuid user_id PK,FK
        bigint revision
        bigint weight_revision
    }
    users ||--o{ forecast_runs : owns
    forecast_runs ||--o{ forecast_inputs : uses
    body_measurements ||--o{ forecast_inputs : supplies
    forecast_runs ||--o{ forecast_points : predicts
    forecast_points ||--o{ forecast_evaluations : receives

    users {
        uuid id PK
    }
    forecast_runs {
        uuid id PK
        uuid user_id FK
        text model_version
        timestamptz cutoff_at
    }
    forecast_inputs {
        uuid run_id PK,FK
        uuid record_id PK,FK
    }
    body_measurements {
        uuid record_id PK,FK
    }
    forecast_points {
        uuid id PK
        uuid run_id FK
        int horizon_days
        date target_date
    }
    forecast_evaluations {
        uuid id PK
        uuid point_id FK
        timestamptz actual_as_of
        numeric actual_kg
    }
```

Each successful run retains all body revisions used to compute its features. An insufficient-data run can have zero inputs and has no points. Each point starts without a score. Evaluation snapshots store the observed daily value and the time at which it was reconstructed. A corrected observation can therefore produce a new score for the same prediction.

## Example history

Fictional dates and values below use one local calendar. The forecast uses the simple last-observation baseline.

| Date | Write | Result |
| --- | --- | --- |
| May 1 | Accept weight A, revision 1, 80.0 kg. | The dashboard shows 80.0 kg. |
| May 2 | Save a 7-day forecast from A1. | The May 9 point is 80.0 kg. |
| May 3 | Correct A to 80.2 kg in revision 2. | The current chart changes. The saved input still points to A1. |
| May 10 | Score May 9 against 79.8 kg. | Signed error is +0.2 kg. |
| May 11 | Correct May 9 to 79.9 kg and rescore. | Latest error is +0.1 kg. Both scores remain available. |

The example illustrates lineage only. Eligibility depends on the chosen model policy. [Daily views and scoring rules](../architecture/DATA_FLOW.md) define how these records become dashboard values.
