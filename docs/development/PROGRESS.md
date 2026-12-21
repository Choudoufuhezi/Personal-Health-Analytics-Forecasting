# Development progress

## v0.0.1 · Infrastructure and database foundation

Local Compose services, a locked Python 3.12 environment, Alembic revision 0001, demo-only synthetic generation and four [API operations](../api/API_CONTRACTS.md) are implemented. PostgreSQL has five project schemas and thirteen tables per database. The staging and analytics schemas are reserved for dbt.

### Local verification

On 2026-12-21 the initial demo run produced 312 body measurements, 360 activity days and 340 sleep sessions across 2025. The personal database held one blank profile and no source records. Swagger and the database status endpoint responded. Ruff, mypy and nine tests passed in Compose. The [GitHub Actions workflow](../../.github/workflows/backend.yml) needs a remote run.

### Backend reading guide

- Start in [main.py](../../apps/backend/app/main.py) for HTTP configuration, health checks and router registration. [profiles.py](../../apps/backend/app/profiles.py) contains the profile request and response types, validation and queries.
- Follow [initialize.py](../../apps/backend/app/initialize.py) for migrations and user creation. In [seed.py](../../apps/backend/app/seed.py), `generate_observations()` works without a database and `seed_demo()` persists the results.
- [API tests](../../apps/backend/tests/test_api.py) cover the HTTP contract. [Database tests](../../apps/backend/tests/test_foundation.py) cover migration, ownership and data integrity. Both use a shared rollback fixture.

After the refactor, Ruff, mypy and 15 tests passed in rebuilt Compose containers. All 1,012 generated payloads matched the existing demo records. The schema remains at revision 0001.

### Limits and backlog

- Local, single-user development only. Separate owner roles limit cross-database connections, but the API process holds both credentials. Authentication, encrypted backups, permanent erasure and export are pending. Keep real records out until those controls are reviewed.
- The schema preserves revisions and rejects changes to history. Forecast eligibility, as-of checks and score validation belong to future services. Demo dates are fixed while ingestion timestamps reflect actual insertion.
- Next implement manual body entry, correction and tombstone deletion with idempotent request keys and CSV validation. Then add dbt views, dashboard charts and baseline evaluation.
- Device access, meal photography, external OAuth, the frontend and forecast computation have no live implementation.
