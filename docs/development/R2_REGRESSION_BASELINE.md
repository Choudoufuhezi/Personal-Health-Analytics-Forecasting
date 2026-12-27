# R.2 - Regression baseline

Recorded on 2026-12-27 against the [R.1 findings](R1_CODEBASE_AUDIT.md). Use this baseline before extracting shared database access in R.3. Run the normal suites after each change. Repeat the separate commit probe when changing database sessions or forecast reads.

## Verified results

| Check | Result |
| --- | --- |
| Backend Compose test service | 209 passed, 2 strict expected failures. Ruff, formatting and mypy passed. |
| Frontend Vitest | 46 in 10 files, including one expected failure. TypeScript and the production build passed. |
| dbt | 42 passed per target, zero warnings or errors on Demo and empty Personal |
| Disposable PostgreSQL probe | Both isolation levels passed |
| Dashboard smoke check | The rebuilt isolated dashboard returned HTTP 200. |

Only fictional data and mock provider responses were used. No live requests to Gemini, USDA, Fitbit or Google sign-in were required. Server rendering exercises conditional content. It does not exercise browser events, focus, mobile photo capture or the lifetime of a mounted dialog. No production deployment or performance benchmark was performed.

## What is protected

| R.1 | Regression evidence |
| --- | --- |
| 01 | [Dish parsing](../../apps/backend/tests/test_photo_api.py) filters an exact normalized parent. [Dish review](../../apps/frontend/src/DishReview.test.tsx) keeps the two photo analyses and checks 240 kcal for one selected bowl versus 480 for two separate servings, including source indexes. |
| 02 | [Mocked batch resolution](../../apps/backend/tests/test_photo_api.py) mixes a success with no result, 429, 503, timeout or a missing nutrient. Check order, a real zero, an unknown value, retained grams, no unapproved fallback and retry of only the unresolved item. [Vision tests](../../apps/backend/tests/test_vision.py) protect the compact request schema and local bounds. |
| 03 | [Forecast rendering](../../apps/frontend/src/Forecast.test.tsx) covers loading, a valid earlier baseline, stale history and an origin-day reading. Both unavailable cases failed before the fix. A completed preview with no baseline now shows its reason without change controls or saving. |
| 04 | [Partial forecast tests](../../apps/backend/tests/test_partial_forecast.py) use 100 complete days ending April 30, 2025. The 7, 14, 30 and 90 day horizons have 85, 78, 62 and 2 measured pairs. The preview and daily archive retain the first three. The strict four-horizon model reports insufficient data, while the seven-day request succeeds. Walk-forward scoring counts one unavailable trial per horizon and no error sample. Repeating the daily batch keeps the original cutoff, inputs and three target dates. |
| 05 | [Food matching](../../apps/backend/tests/test_photo_api.py) separates candidate eligibility from selection, verifies provider identity after a portion edit and checks that a stale active revision triggers a fresh lookup. |
| 06 | [Meal session tests](../../apps/frontend/src/mealSession.test.ts) exercise the same merge used by the dialog. Late results cannot replace edited or removed rows. Photo retries and removals preserve indexes. [Session status](../../apps/frontend/src/GoogleAccount.test.tsx) hides private content on failure or expiry. [Meal API tests](../../apps/backend/tests/test_meal_api.py) cover save idempotency. |
| 08 | [Concurrent reads](../../apps/backend/tests/disposable_snapshot.py) check both isolation levels, source IDs, stored input days, the archive cutoff and historical replay. |
| 09 | [Rounding](../../apps/backend/tests/test_meal_analytics.py) captures the current receipt and daily values of 50.00 and 50.01 kcal on a 50.005 tie. Two such meals total 100.01 kcal at daily grain. Revisit this expectation with the R.9 rounding decision. |

### Three expected failures

These cases stay executable. A corrected result makes the expected-failure marker fail the suite. Remove the marker when delivering the correction and retain the assertion or replace it with the agreed behavior.

- R1-01, backend `test_decomposed_bowl_contributes_only_its_components[beef noodle soup]`. The more specific parent can still appear among its own ingredients. R.4 should ensure one contribution per portion.
- R1-01, frontend `it.fails` in DishReview. Two differently named views of the same bowl currently escape the duplicate prompt. In R.5 preserve the user's ability to keep two separate bowls.
- R1-02, backend `test_rate_limit_can_be_distinguished_from_no_match`. The batch response currently loses the provider failure reason. In R.4 assert the actual reason codes after adding them.

pytest lists the two backend cases as `xfailed`. Vitest includes the frontend case in its passing count. The other assertions run normally. No expected failure covers the fixed baseline or the partial forecast contracts.

## Repeat the checks

From the repository root with the [local prerequisites](SETUP.md), run the standard suites under a fresh Compose project with free ports. The dashboard build also runs Vitest and TypeScript.

```powershell
$project = "trajectory-check-" + [guid]::NewGuid().ToString("N")
$env:API_PORT = "18365"
$env:DASHBOARD_PORT = "15365"
docker compose -p $project config --quiet
docker compose -p $project up -d --build --wait
docker compose -p $project logs dbt
docker compose -p $project run --rm --no-deps --build test
docker compose -p $project down
```

Run these commands in a fresh PowerShell window so temporary port settings stay separate from normal development. Use `npm.cmd --prefix apps/frontend test` for an uncached host run after installing frontend dependencies.

### Disposable two-connection probe

The writer commits synthetic records. This file deliberately sits outside pytest's default filename pattern. The [Compose override](../../compose.regression.yaml) replaces PostgreSQL storage with tmpfs and enables a test marker. The probe checks the Demo identity and marker before writing. Use a fresh project for each run. The override and explicit project name must be present throughout.

```powershell
$project = "trajectory-snapshot-" + [guid]::NewGuid().ToString("N")
$compose = @("-p", $project, "-f", "compose.yaml", "-f", "compose.regression.yaml")
$config = docker compose @compose config --format json | ConvertFrom-Json
$storage = $config.services.db.volumes | Where-Object { $_.target -eq "/var/lib/postgresql/data" }
if ($storage.type -ne "tmpfs") { throw "Expected disposable PostgreSQL storage" }
try {
    docker compose @compose run --rm --build test pytest -q -p no:cacheprovider tests/disposable_snapshot.py
    if ($LASTEXITCODE -ne 0) { throw "Snapshot probe failed" }
} finally {
    docker compose @compose down
}
```

The first write begins before the cutoff. It commits after the reader loads the daily mart and before it reads measurements. A second write begins and commits after the cutoff. The read-committed reader sees the first measurement in the second query. The repeatable-read reader does not. Both exclude the later revision and preserve the inputs they used in the archive. A fresh replay at the original cutoff sees the first measurement under both settings.

This demonstrates a visibility difference between transactions. The probe selects isolation levels explicitly and exercises the shared history and archive functions. It does not simulate a complete HTTP request or scheduler tick. R.7 should decide the snapshot policy before consolidating those paths.
