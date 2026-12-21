# Working on Trajectory

Trajectory is a single-user, local health analytics project. Read README.md and the relevant design documents before changing behaviour. Keep the personal narrative intact.

- Run commands from the repository root. See [setup and verification](docs/development/SETUP.md). The backend lives in apps/backend. Keep dependencies in pyproject.toml and commit uv.lock alongside dependency changes.
- Treat app/schema_v1.py as the frozen SQLAlchemy definition used by migration 0001. Add an Alembic revision for later changes. Keep ownership keys, UTC instants, provenance, units and append-only history intact. Update the ERD and dictionary with schema changes.
- Use only fictional fixtures for development and tests. Never commit credentials, personal exports or health records. Keep personal and demo connections separate. Do not reset persistent volumes to resolve migration errors.
- Keep provider calls outside request models and database definitions. Do not claim live integrations without an authorized test. The source studies describe future work.
- Preserve forecast input cutoffs and evaluate chronologically. Keep missing observations distinct from zero. Do not derive clinical conclusions from these data.
- Before handoff, run the Compose checks, report any skipped checks and update development progress, limitations and relevant API documentation.
