# Local development · v0.0.4

Install Docker with Compose v2.17 or later in Linux container mode and Python 3.10+ for local credential generation. The image supplies Python 3.12, uv and PostgreSQL runs in a separate container. No host PostgreSQL, Google account or paid API is required.

## Start from the repository root

```powershell
python scripts/setup.py
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/api/v1/status
```

The first lines work in a POSIX shell too. Substitute `python3` and `curl -fsS` as needed. Make users can run `make up`. The first build downloads images and packages. [Swagger UI](http://127.0.0.1:8000/docs) loads assets from a CDN. [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) is local.

The setup script creates .env with separate random passwords and leaves any existing file alone. Keep it private. If port 8000 is busy, change API_PORT in .env and recreate the API service. Never publish resolved Compose configuration. The database creates roles only on first volume initialization. Replacing .env later does not rotate those roles. Keep the original file with protected backups.

## Dashboard

Demo is open locally. Personal API reads and writes now require [Google sign-in](../integrations/GOOGLE_LOGIN.md). No Google credentials are needed for demo or the test suite.

Open [Trajectory](http://127.0.0.1:5173) after startup. Set DASHBOARD_PORT in .env to change the host port. The dashboard service uses the internal API port, independent of API_PORT. See [dashboard development](DASHBOARD.md) for local Node commands, data handling and limitations.

## Nutrition upgrade

Run the normal Compose startup with --build to apply 0002 and rebuild the views. The separate demo-nutrition-v1 source also populates existing demo volumes once. Never reset a volume for this upgrade. The migration refuses a downgrade while nutrition history exists, including deleted records. Use an isolated project for migration experiments.

## What runs

- db uses a private PostgreSQL 17 volume. No host port is published. Each database has its own non-superuser owner. CONNECT is revoked from PUBLIC on both databases.
- init runs Alembic for demo and personal, creates a local profile in each and seeds only trajectory_demo. Exit code 0 is expected. Existing profiles remain intact. Each demo dataset spans 2025 with deterministic values, random record IDs and real ingestion timestamps. It cannot simulate historical data availability for backtests yet.
- dbt runs after init and builds and tests both targets before API startup. Its container exits successfully. The views reflect committed edits automatically. See [analytics](../analytics/ANALYTICS.md) for the data flow.
- scheduler runs the [daily forecast](../analytics/FORECASTING.md#daily-schedule) in the Personal database without provider credentials or exposed ports. Inspect with `docker compose logs --tail 30 scheduler`. Pause with `docker compose stop scheduler` and resume with `docker compose start scheduler`. No browser session is needed. Opening Personal > Trajectory shows the scheduled attempts for today.
- api serves only the local loopback interface. Any local process with access can read or change a profile. The dataset selector is not authentication. Do not expose it to a LAN or the internet.

## Commands

See the [R.2 regression baseline](R2_REGRESSION_BASELINE.md) for the expected failures and the separate, disposable two-connection test.

| Task | PowerShell or shell | Make |
| --- | --- | --- |
| Start after setup | `docker compose up -d --build --wait` | `make up` |
| Inspect | `docker compose logs --tail 50 init api` | `make logs` |
| Repeat migrations and demo seed | `docker compose run --rm --build init` | `make migrate` or `make seed` |
| Rebuild and test both dbt targets | `docker compose run --rm --build dbt` | `make dbt` |
| Check after startup | `docker compose run --rm --build --no-deps test` | `make test` |
| Restart API | `docker compose restart api` | `make restart` |
| Stop and retain data | `docker compose down` | `make down` |

The test service runs Ruff, formatting checks, mypy and pytest against the demo database. Test changes roll back. Use a fresh Compose project name for independent migration experiments. Do not remove an existing volume to resolve connection problems. Inspect init logs first.

For host editing, install uv, then run `uv sync --locked` and `uv run --locked ruff format .` from apps/backend. The database hostname resolves within Compose. Run the application tests there.

## Optional phone access

See the [private Tailscale trial](PRIVATE.md) for a second HTTPS dashboard and instructions to stop it.

## Local release workflow

Develop and run automated tests with synthetic data in a separate Compose project using distinct ports and volumes. After tests pass, run `docker compose up -d --build --wait` from the repository root with the original local configuration. Preserve the PostgreSQL volumes and OAuth settings. Verify the dashboard in a browser at http://127.0.0.1:5173 and check the Google callback on that same origin before committing and pushing. Stop the isolated project using its explicit project name. Keep Google sign-in on the registered main origin.
