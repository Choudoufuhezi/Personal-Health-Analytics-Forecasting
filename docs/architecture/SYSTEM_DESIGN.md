# Trajectory · Technical architecture

**v0.1.0 design proposal** · [ERD](../database/ERD.md) · [Data dictionary](../database/DATA_DICTIONARY.md) · [Data flow](DATA_FLOW.md)

**Implemented in v0.0.3** — Compose starts PostgreSQL, migrates both databases and seeds demo observations. Both dbt targets must build and pass tests before API startup. The frontend remains planned. See the [running services](../development/SETUP.md).

The first release should let one person enter a measurement, inspect its history, save an eligible weight forecast and later check the result. Activity and sleep provide context. Whether seeing a forecast changes behaviour is a separate research question. Prediction accuracy alone cannot answer it.

## Local deployment

```mermaid
flowchart LR
    Browser[React dashboard] -->|Same origin| API[FastAPI]
    API --> Intake[Import and measurement services]
    API --> Read[Profile and dashboard queries]
    API --> Model[Python forecast and evaluation]
    Intake --> DB[(PostgreSQL)]
    Read --> DB
    Model --> DB
    Migrate[Alembic] --> DB
    Views[dbt Core] --> DB
```

These boxes represent responsibilities. FastAPI runs the Python modules in one application. Docker Compose starts PostgreSQL, waits for readiness, runs Alembic migrations and builds dbt views before serving the dashboard. Fail startup on incompatible schemas. Keep the first implementation synchronous for small imports and baseline fits. Revisit background jobs if measured latency warrants them.

| Boundary | Owns | Contract |
| --- | --- | --- |
| React and ECharts | Profile, entry forms, charts, forecast review | Display mode and units on each screen. Distinguish observed, smoothed and predicted series. Show missing-data reasons. |
| FastAPI and Pydantic | Request validation and local user context | Resolve owner and database from the active server context. Never trust a client-supplied owner or database name. |
| SQLAlchemy and Alembic | Tables, indexes and transactional writes in app, raw and forecasting | One accepted event and its typed row commit together. Migrations own all physical tables. |
| dbt Core | staging and analytics views | Build one set of SQL definitions for current and historical reads. Views reflect committed edits without a rebuild. |
| Python forecasting | Eligibility, model fitting and scoring | Save a run, its input links and all points atomically. A failed write leaves no partial forecast. |

## Dataset and file boundaries

Use two PostgreSQL databases on the same local instance, each migrated independently. Each has its own restricted application role and connection pool. A server-side allowlist maps the personal and demo selectors to fixed pools. Bind each request to one selection, scope cache keys by dataset and owner, cancel pending reads and clear forms on a switch. Never move rows between modes. The seed command checks the demo database identity and uses a fixed random seed. A fresh personal database starts empty.

| Planned location | Contents | Version control |
| --- | --- | --- |
| `analytics/ingestion/` | CSV adapters and synthetic generator code | Track code and fictional test fixtures only |
| `analytics/dbt/` | SQL views, reusable transformations and tests | Track definitions |
| `apps/backend/app/forecasting/` | [Weight model interface](../analytics/FORECASTING.md) and point-in-time snapshots | Track code and model specifications |
| `data/synthetic/` | Optional generated demo files | Ignore generated output |
| Local application data outside the repository | Temporary uploads, user-requested exports and backups | Never track |
| Private PostgreSQL volume | Tables, views and indexes | Never track |

These are proposed locations. Add ignore rules before generating data. Stream CSV uploads where possible, limit size and type, discard temporary files after processing and persist only approved fields. Keep sensitive values out of errors and logs.

## Access, export and deletion

- Bind the web endpoint to loopback. Keep PostgreSQL internal to Compose. Restrict hosts and origins, keep secrets server-side and avoid external calls. A responsive mobile layout can be tested locally. LAN access requires a separate access-control and transport design.
- Export only the selected user's data, with units, timestamps, provenance and model versions. Warn that the resulting file contains personal information.
- Ordinary deletion appends a tombstone. Explain that source history and saved forecasts remain. A permanent user purge is a separate confirmed operation. In one transaction remove evaluations, points, input links, runs, typed rows, quality events, source records, ingestion runs, sources, profile and user in dependency order. Clear caches and temporary files. Separately managed exports and backups need their own retention policy.

## Build order

1. Create the personal and demo databases, owner constraints, migration tests and synthetic fixtures.
2. Deliver body entry, corrections, CSV import and daily trends end to end. Add activity and sleep context.
3. Save a baseline forecast and reproduce its inputs. Score it after the target day. Verify the [acceptance cases](DATA_FLOW.md#acceptance-cases) before enabling saved personal forecasts.

Live wearable connections, nutrition images, causal simulations, shared access and behavioural experiments are outside this release.
