# Development progress

## R.2 - Regression tests and baseline

[Regression baseline](R2_REGRESSION_BASELINE.md) covers the four P1 findings from R.1, saved food reuse, draft edits, session status, rounding and concurrent forecast reads. The dashboard now respects an unavailable forecast baseline. The meal row merge was extracted unchanged to test late responses. There are no API, model, migration or isolation-level changes.

The standard backend suite passed 209 tests with two expected failures. Vitest accepted 46 cases including one expected failure. The disposable PostgreSQL probe passed both isolation cases. Each dbt target passed 42 checks. Renamed dish overlap and provider failure reasons remain open for R.4 and R.5. Browser interactions and real integrations remain outside these tests.

## R.1 - Codebase audit and technical debt report

The [audit at 54db903](R1_CODEBASE_AUDIT.md) records ten findings, reproduction cases, verification results and the R.2 to R.10 sequence. R.2 starts with mixed-dish overlap, lookup failure reasons, missing forecast baselines and partial horizon results. The audit leaves application behavior unchanged.

The isolated run passed 198 backend tests, 36 frontend tests and 42 dbt checks per target. The additional probes used fictional inputs and mocked providers. Browser and phone interactions, live integrations, concurrency and long-history costs still need separate checks.

## Gemini structured output repair

Gemini rejected the nested dish schema with HTTP 400 before recognition. The adapter now sends a compact generation schema and validates all response bounds locally. A synthetic blank JPEG reproduced the original state limit and returned zero items with the fix. The dashboard distinguishes this failure from food lookup errors. No personal photo was used for this check.

## Milestone 2.10 - Dish review and nutrition matching

[Meal logging](DASHBOARD.md#log-a-meal) groups each photo into dishes and keeps component editing optional. [Batch resolution](../api/MEALS.md#dish-review-and-batch-resolution) reuses recent confirmed USDA matches, filters incompatible foods and offers opt-in AI nutrition drafts. The existing analysis JSON and portion links retain the original suggestions. No migration is required.

The two-question limit applies to food identity suggestions. Duplicate portions, missing matches and invalid weights can still require attention. Ingredient grouping, portion ranges and the 50 kcal priority threshold are heuristics. Alias coverage is limited. Similar descriptions can still produce false matches and differently named repeats may be missed. Fictional fixtures cover matching, consent, portions and persistence. Real-world match accuracy, review time, model costs and mobile usability remain to be measured.

## Forecast evaluation dashboard

[Accuracy](../analytics/FORECASTING.md#accuracy-dashboard) compares immutable Personal forecasts against the latest measured targets. It includes matched comparisons, individual errors, interval coverage when available, and a fictional walk-forward demonstration. The complete history for one horizon currently loads in one response. Personal interval calibration and automatic model selection remain outside this release.

## Local-time scheduling and committed edits

Revision 0009 adds a Personal scheduler for four models, dashboard change detection and append-only target observations. [Timing and retry rules](../analytics/FORECASTING.md#daily-schedule) cover restarts, profile zones and late data. Automatic provider sync remains open.

## Live forecast persistence

Personal can manually save an eligible Ridge or OLS preview and retrieve the latest 30 runs via the [API](../api/API_CONTRACTS.md). Revision 0008 supports 14-day points and deduplicates retries. Daily snapshots duplicate some local data for reproducibility. Scheduled attempts are separate from this manual archive. Synthetic checks cover access, hidden weight, stale and repeated saves, partial horizons and archived results.

## Energy balance eligibility

Daily balance, trailing means, weekly summaries and coverage now require complete intake and recorded expenditure on a closed local day. Logged intake retains partial totals. See [energy balance](../analytics/ANALYTICS.md#nutrition-and-energy-balance).

176 backend tests and 25 frontend tests passed. Checks include reopening a day, a zero intake override, profile time zone boundaries and a narrow-screen summary with no eligible balance days.

## Meal sessions and multi-photo review

A browser draft supports six independently analyzed photos, retries, additions, repeat checks and portion adjustments. One immutable snapshot preserves the source of each suggestion. See [dashboard instructions](DASHBOARD.md#log-a-meal). No migration is needed beyond 0007.

175 backend tests and 24 frontend tests passed. A simulated 375px browser flow exercised a failed second upload, retry, duplicate removal, adding half a portion, appending and removing a third photo and saving a single meal. Physical camera capture and live model behavior were not tested.

## Meal logging - optional AI nutrition fallback

When USDA results are unsuitable, request a text-only estimate and accept the portion explicitly. Migration 0007 separates per-item nutrition sources from photo recognition. The daily meals view counts AI items. See [meal API](../api/MEALS.md).

174 backend and 20 frontend tests passed. A 375px browser check used simulated provider and account responses for the unmatched tofu skin workflow. No live provider request or personal meal was used.

## Milestone 2.3.5 - Weight-change regression and visual preview

[OLS and Ridge](../analytics/REGRESSION.md) fit separate change targets and report diagnostics. Demo > Trajectory displays projections, historical error bands and three scales. Signed-in Personal previews show training shortfalls and omit error bands. The seven-model event-time comparison uses synthetic observations. Forecast persistence and validated interval coverage remain pending.

Isolated Compose ran both dbt targets, 172 backend tests, Ruff, mypy and the dashboard build with 19 frontend tests. Headless Edge verified desktop and 375px dark Demo layouts and model and scale switching. No personal records were used.

## Milestones 2.3.3, 2.3.4 and 2.4 - Baselines and walk-forward evaluation

[Walk-forward results](../analytics/BACKTESTING.md) cover 365 synthetic origins. The internal runner scores exact measured targets, reports individual and shared sample sizes, and supports revision-aware replay. No personal forecasts or model selection are enabled. Regression, persistence and HTTP predictions remain pending.

Both isolated dbt targets, 165 backend tests, Ruff, mypy and the dashboard test and build stages passed. The synthetic CLI ran separately from the database replay tests.

## Milestone 2.3.2 - Naive weight forecast

[The persistence baseline](../analytics/FORECASTING.md#naive-forecast) repeats the latest measured daily median across requested horizons when it falls within seven completed local days. Coverage uses the final seven days of the selected range for its provisional check. Forecast persistence, HTTP predictions and evaluation are pending.

Isolated Compose completed both dbt targets, Ruff, mypy, 153 backend tests and the dashboard test and build stages. Seven new backend cases include the synthetic calendar, measurement age thresholds and a rollback-only Demo run. No personal data were used.

## Milestone 2.3.1 - Forecasting architecture and model interface

The [internal weight model interface](../analytics/FORECASTING.md) supplies frozen point-in-time histories, local target dates, measured revision IDs and explicit insufficient-data results. Estimators and saved runs are pending. The 14-day horizon requires a database migration before persistence.

Isolated Compose ran migrations and both dbt builds. Ruff, formatting, mypy and 146 backend tests passed, including 17 new contract and snapshot tests. No frontend changes or live personal data checks.

## Milestone 2.2 - Missing data strategy

[Policy and experiment results](../analytics/IMPUTATION.md) cover meal-day reviews, short-gap estimates, historical cutoffs and observed-only thresholds. Migration 0006 precedes the dbt rebuild. The synthetic masking experiment found no next-day improvement at 20% random masking. Estimates remain optional.

## Milestone 2.1 - Data quality and forecast readiness

[Coverage](DASHBOARD.md#forecast-readiness) now shows selectable timelines, gap dates, last observations, longest gaps, shared observation days and provisional sample thresholds for four weight models. These checks use the selected history and do not run forecasts. Milestone 2.2 adds missing-data treatment and historical cutoffs.

Both dbt targets passed 40 checks each. Ruff, mypy, 124 backend tests and 13 frontend tests passed. Formatting excluded the pre-existing missing newline in app/measurements/models.py. Edge verified Demo timelines, range changes, dark mobile layout and weight hiding with a simulated profile. No personal health records were used for browser verification.

## Milestone 2 - Daily features and trends

The [daily feature view](../analytics/ANALYTICS.md#daily-features) returns seven-calendar-day averages, observation counts and one-day lags for energy intake, expenditure, paired balance, sleep, steps and active minutes. The dashboard adds energy views and optional rolling lines for steps and sleep. These features use the latest records. Historical forecast evaluation still requires revision cutoffs. Missing meals can bias intake and balance.

Both dbt targets passed 40 checks. Ruff, mypy, 123 backend tests and nine frontend tests passed. Formatting excluded the existing missing newline in app/measurements/models.py. Browser checks on Demo covered energy inspection, day navigation and mobile layouts. The Google sync CLI also supports weight-only backfills.

## Google Health weight sync

[Weight sync](../integrations/GOOGLE_HEALTH.md) adds a read-only grant and independent checkpoint in migration 0005. Body analytics now consume confirmed Google weight samples through the existing measurement views. Both databases migrated and passed 38 dbt checks each. Backend checks passed with 121 tests and formatting excluded the existing missing newline in app/measurements/models.py. Nine frontend tests passed. Edge verified the upgrade prompt and result counts with fictional grants. Live weight sync and a weight-only backfill were verified after renewed consent.

## Live meal workflow verification

An isolated Compose project with a temporary PostgreSQL database and a fictional signed-in session exercised the [dashboard workflow](DASHBOARD.md#log-a-meal) in Edge. An anonymous request returned 401. A consented upload reached Gemini, the reviewer selected an alternative and adjusted portions, and USDA returned live matches and nutrient values. The confirmed meal, item snapshots and original estimate appeared in PostgreSQL. Retrying the same submission produced one meal. The dbt daily view matched the saved amounts, and Overview and Daily log displayed the rounded values without a manual refresh. Both dbt targets passed 38 checks.

One earlier attempt lost the browser inspection response and another returned HTTP 502 from vision analysis. Neither created a meal. A separate retry completed successfully. The test used illustrative portions and did not validate portion accuracy or repeat Google sign-in. The temporary stack was removed. No personal diary entries were created.

## Daily meal aggregation

[Daily analytics](../analytics/ANALYTICS.md) now sums current confirmed portions by local day. Explicit daily values take priority per nutrient. The daily API exposes contributing meal revision IDs. Saving in Personal refreshes the dashboard, including the first meal on an empty timeline. A logged day may still be incomplete.

Both dbt targets passed 38 checks using full Jinja parsing after intermittent dependency discovery failures with the static parser. Ruff, mypy, 115 backend tests and nine frontend tests passed. Formatting excluded the existing missing newline in app/measurements/models.py. Demo rollback tests exercised edits, deletion, coverage, weekly averages and mixed intake sources. Edge used simulated requests to verify automatic chart refresh. The subsequent live workflow check above covers inference and isolated writes.

## Frontend upload and review

[Personal meal logging](DASHBOARD.md#log-a-meal) supports local photo preview, opt-in analysis, corrections and USDA lookups, portion changes, confirmed saves and recent meals. The dashboard build and nine frontend tests passed. Headless Edge exercised fictional responses for a corrected suggestion, rate limiting, retry with the same submission key and narrow layouts. Unauthenticated listing returned 401. Live provider calls and personal writes were skipped. Daily aggregation remains pending.

## Photo analysis API

[Personal previews](../api/MEALS.md#photo-analysis) now expose the destination, photo analysis, reviewed USDA search and selected food portions. The dashboard proxy forwards preview requests. Simulated providers and a fictional image verified the handoff to a rollback-only meal save. Compose checks passed with 113 backend tests. The formatting check excluded the existing missing newline in app/measurements/models.py. Live external inference through HTTP, the upload UI and daily aggregation remain unverified or pending.

## Confirmed meal API

[Meal CRUD](../api/MEALS.md) supports manual and reviewed items, optional model provenance, idempotent creation, version-checked edits and deletion, and inclusive local-date lists. Item values come from PostgreSQL snapshots. Meal totals preserve unknown nutrients. The shared ingestion writer now handles a backward wall-clock adjustment without violating the run duration check.

Compose lint, type checks and 106 backend tests passed. Formatting checks excluded the pre-existing missing newline in app/measurements/models.py. Photo analysis over HTTP, dashboard entry and dbt aggregation remain pending.

## Meal schema and migration 0004

[Meal revisions](../database/DATA_DICTIONARY.md#appmeals) now support immutable item snapshots and optional model analysis. The migration ran on both local stores without changing source or daily nutrition counts. Isolated migration checks covered a fresh install, downgrade and upgrade without meal data, and refusal to downgrade after a meal deletion. All 94 backend tests passed in the isolated project. Both local dbt targets passed 18 tests each. Ruff formatting excluded an unrelated missing final newline in app/measurements/models.py.

The CLI still previews only. Dashboard entry and [daily reconciliation](../api/NUTRITION.md#meal-storage-migration-0004) remain pending. No automatic backfill from daily totals or photo retention.

## Conditional food review

The CLI prompts for a choice only when the vision provider returns alternative identities. A fictional topping test verifies that selecting whipped cream uses its own portion range and sends only that choice to USDA. The revised schema has been exercised with simulated provider responses. A live Gemini trial returned multiple candidates. Accuracy across meals remains unverified.

## Meal photo preview

The [read-only CLI](../integrations/MEAL_PREVIEW.md) supports optional Gemini and OpenAI-compatible suggestions, reviewed USDA matches and meal totals. A public cooked rice search and detail lookup ran against USDA. Vision providers were tested with simulated responses only. Live photo accuracy and cost remain unverified. Compose checks passed with 74 backend tests. No meal persistence or dashboard upload yet.

## Google Health import

[Sync Fitbit](../integrations/GOOGLE_HEALTH.md) imports daily activity and sleep sessions into Personal on demand. The live seven-day pilot, replay and 90-day backfill ran locally. App totals can differ from Google aggregates. Automated checks use fictional data. Scheduled sync, provider deletion handling and vitals remain future work.

## Google identity and Health consent

[Google sign-in](../integrations/GOOGLE_LOGIN.md) now gates Personal reads and writes. Demo stays open. Optional Google Health consent stores encrypted grants separately from observations. Compose build, 52 backend tests, both dbt targets, the local setup helper with fictional credentials and browser checks passed. Identity and grant tests used simulated responses.

## v0.0.4 - Read-only dashboard

The [React dashboard](DASHBOARD.md) uses the live local API. Overview, daily log and coverage share the selected dataset and date range. Compose serves it at http://127.0.0.1:5173. Local checks covered the production build, Vitest, browser layouts and interactions, the 48 backend tests and both dbt builds. A remote CI run is pending. The weight chart carries the final seven-day average forward one day as a visual reference only. Editing, uploads and forecasts remain future work.

## Daily nutrition backend

[Daily totals](../api/NUTRITION.md) support intake, three macronutrients and optional expenditure. Revision 0002 extends both stores. Each dbt target passed 13 views and 18 tests. Local Compose checks passed Ruff, formatting, mypy and 48 backend tests. Demo API verification found 332 intake days and 327 paired days in 2025. Meals, food recognition, nutrition CSV import and dashboard integration remain future work.

## Dashboard design study

The interactive preview now combines weight, daily energy averages, paired bars, macronutrients and a shared log. Switch ranges or inspect June 27 to see how missing intake affects the balance. The June fixture is independent of the backend demo.

The [design system](../../design-system/trajectory/MASTER.md) includes light and dark tokens and a [local preview](../../design-system/trajectory/preview.html). Open the HTML file directly in a browser. The chart uses fictional June measurements and a fixed scale. API integration, forecasts and a production dashboard remain future work.

## v0.0.3 - dbt and analytical data marts

The [analytics layer](../analytics/ANALYTICS.md) adds 12 views per database, four read endpoints and a separate locked dbt environment. No physical schema change was needed. Compose runs migrations, demo seeding and both dbt builds before API startup.

Local validation passed for both targets with 12 models and 16 data tests each. Ruff, formatting, mypy and all 38 backend tests passed. HTTP checks returned 365 daily rows, 365 trend rows, 53 weeks and five coverage metrics for demo. The empty personal store returned no analytics rows. GitHub Actions still needs a remote run.

The [analytics routes](../../apps/backend/app/analytics.py) handle date ranges and database queries. [Response models](../../apps/backend/app/analytics_models.py) define the JSON fields. See the [weight example](../analytics/ANALYTICS.md#trace-one-weight-through-the-code) for the SQL reading order.

The next milestone is the v0.0.4 dashboard. Current views cover the observed calendar span. Historical point-in-time reconstruction, forecast performance, authentication and permanent erasure are still pending.

## v0.0.2 · Measurement entry and CSV ingestion

The [measurement API](../api/BODY_MEASUREMENTS.md) supports listing, reading, creating, replacing and deleting observations plus CSV submission and report retrieval. It reuses revision 0001. No migration or dependency changes were needed.

The [routes](../../apps/backend/app/measurements/routes.py) select the dataset. [Models](../../apps/backend/app/measurements/models.py) validate units and normalize timestamps. [Storage](../../apps/backend/app/measurements/store.py) serializes writes per local profile and preserves prior revisions. The [CSV importer](../../apps/backend/app/measurements/csv_import.py) shares these checks. [Import reports](../../apps/backend/app/measurements/import_reports.py) store row diagnostics and reconstruct the result of a previous submission.

Compose validation, Ruff, formatting, mypy and all 30 tests passed locally. The rebuilt service returned version 0.0.2 and served Swagger and demo observations. Write tests used PostgreSQL transactions rolled back after each test.

**Limits** — Only body measurements support writes. CSV import is synchronous, metric-only and limited to 1,000 rows and 1 MiB. Unexpected database errors roll back the run. Deletion preserves history. Authentication, permanent erasure and backups remain pending. Next up is v0.0.3 with dbt and daily analytical views.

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
- Manual entry, corrections, deletion revisions and CSV validation shipped locally in v0.0.2.
- Device access, meal photography, external OAuth, the frontend and forecast computation have no live implementation.
