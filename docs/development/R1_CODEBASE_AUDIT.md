# R.1 - Codebase audit and technical debt report

Reviewed on 2026-12-27 at `54db903` on `main`. All examples use fictional data. This is a documentation-only baseline. Source links and line numbers refer to that revision.

## Decision

Keep the single FastAPI application, React dashboard, PostgreSQL databases, dbt models and forecast worker. Start R.2 with regression tests at the boundaries where a user can get a misleading answer. Move code in small changes after those tests pass. Keep deliberate behavior changes in separate commits so reviewers can see exactly which results change.

| ID | Priority | Evidence | User or engineering consequence | Delivery |
| --- | --- | --- | --- | --- |
| 01 | P1 | Parser and grouping probes | A bowl or its ingredients can contribute twice | R.4 and R.5 |
| 02 | P1 | Mocked provider responses | An outage can look like an unrecognized food | R.4 and R.8 |
| 03 | P1 | Rendered forecast component | An old measurement can be labelled as the forecast baseline | R.7, small fix after R.2 |
| 04 | P1 | Two model paths compared | Consolidating them could suppress valid horizons | R.7 |
| 05 | P2 | Matching function probes | A previous choice can hide a preparation mismatch | R.4 |
| 06 | P2 | State and component inspection | Retrying, editing and losing a session can affect the same draft | R.5 and R.6 |
| 07 | P2 | Imports and transaction inspection | Unrelated HTTP routes own shared database access | R.3 |
| 08 | P2 | Transaction inspection | Concurrent commits could affect forecast reproducibility | R.2 and R.7 |
| 09 | P2 | Database comparison | Meal and daily rounding differ at 0.005 kcal ties | R.9 |
| 10 | P3 | Query and storage inspection | History size affects request and archive cost | Measure before optimizing |

P1 warrants a test before related edits. P2 belongs in the relevant module review. P3 needs measurements before new infrastructure. The probes establish specific behaviors. They do not establish how often these occur in real meals or personal forecasts.

## Where changes concentrate

| Tracked source at the baseline | Files | Nonblank lines |
| --- | ---: | ---: |
| Backend application Python | 55 | 5,362 |
| Frontend TypeScript and TSX excluding tests | 21 | 3,299 |
| Frontend CSS | 5 | 1,054 |
| dbt model and macro SQL | 21 | 485 |
| Application subtotal | 102 | 10,200 |
| Migration Python | 10 | 493 |
| Backend test Python including fixtures | 21 | 2,789 |
| Frontend test TypeScript and TSX | 8 | 379 |
| dbt singular test SQL | 10 | 96 |
| Total in these categories | 151 | 13,957 |

Count tracked files under `apps/backend/{app,migrations,tests}`, `apps/frontend/src` and `analytics/dbt/{models,macros,tests}` by the extensions above. Count lines containing non-whitespace including comments. Exclude configuration, YAML tests, dependencies, tooling, skills and documentation. The backend has 44 HTTP decorator matches for GET, POST, PUT, PATCH and DELETE. Test line counts do not measure coverage.

For the last 16 commits through `54db903`, take `git log -16 --format=%H 54db903` and count each path once per `git diff-tree --no-commit-id --name-only -r <sha>`. Limit to Python, TypeScript, TSX and SQL in the application, frontend source and dbt models, excluding `.test.` files.

- [analytics.py](../../apps/backend/app/analytics.py) changed in seven commits, [MealLogger.tsx](../../apps/frontend/src/MealLogger.tsx) in six, [main.tsx](../../apps/frontend/src/main.tsx) and [readiness.ts](../../apps/frontend/src/readiness.ts) in five each.
- MealLogger and FoodReview changed together four times. The same count applies to analytics and main, and to Quality and readiness. These are useful places to examine contracts. Shared feature work also causes files to change together.
- [Charts.tsx](../../apps/frontend/src/Charts.tsx) has 532 nonblank lines and three state hooks. MealLogger has 433 and twelve. Prioritize the interactions in the latter. Splitting charts by line count offers less immediate protection.

## Findings and regression cases

### 01. A mixed dish can overlap its ingredients or a second photo

[Photo parsing](../../apps/backend/app/vision/schemas.py#L85-L131) compares sorted, normalized tokens. In an ingredient-based dish named `noodle soup`, the input `[noodle soup, beef, noodles]` yielded `[beef, noodles]`. Changing the first item's food and canonical name to `beef noodle soup` kept all three. Separately, [groupDishes](../../apps/frontend/src/dishGroups.ts#L17-L38) gave two photos named `noodle soup` and `beef noodle soup` two unflagged groups. A person approving both could count a portion twice. No saved personal record was examined.

**R.2 case** Extend [photo API tests](../../apps/backend/tests/test_photo_api.py#L387) and [dish review tests](../../apps/frontend/src/DishReview.test.tsx) with the exact parent, renamed parent, two views of one bowl and two bowls actually eaten. Check the final item list, energy total and photo references.

**Change** Make the contribution of a dish explicit. Count either one whole-dish estimate or its components. Surface plausible overlaps once at dish level and let the user keep distinct servings. Preserve original suggestions and never delete a portion solely on fuzzy text similarity.

### 02. Food lookup loses the reason for review

With an empty saved library, estimates disabled and a mock HTTP transport, resolve one `cooked rice` suggestion. [Batch resolution](../../apps/backend/app/meals/resolution.py#L149-L196) returned the same result for HTTP 200 with an empty foods list, HTTP 429 and HTTP 503.

```json
{"source":"review","item":null,"draft":null}
```

The user cannot tell whether to change the name or retry later. Opt-in estimates can obscure the failed lookup. This finding concerns the lookup stage. The [Gemini schema repair](PROGRESS.md#gemini-structured-output-repair) addressed a separate recognition failure.

**R.2 case** Mock empty results, a rate limit, an unavailable provider, a timeout and missing nutrients alongside one successful item. Verify order, successful portions, consent and per-item retry. Keep the compact [Gemini request schema](../../apps/backend/app/vision/gemini.py) and strict local validation covered.

**Change** Carry a structured stage and reason alongside the existing source. Distinguish a missing match from a retryable provider failure. Retry unresolved lookups without re-uploading the image. Record counts, duration and status class only. Exclude food names, bodies, photos, tokens and user identifiers.

A batch of 20 unmatched items can require up to two searches and one detail request each, plus optional ranking and estimation calls. Four lookup workers limit concurrency. The [proxy read timeout](../../apps/frontend/nginx.conf#L33) is 120 seconds. This estimate describes request volume. Latency remains unmeasured. Introduce a batch time budget, respect rate limits and keep partial successes. Measure calls per meal and tail latency on scripted responses.

### 03. The forecast view replaces an explicit missing baseline

Render [Forecast](../../apps/frontend/src/Forecast.tsx#L14-L22) with a cached Personal Ridge preview for 2025-05-01. Set both baseline fields to null, supply a seven-day point with no prediction and one historical row of 75 kg on 2025-04-19. Server rendering showed both **Baseline 75.00 kg measured Apr 19, 2025** and **No measured weight in the last seven completed days.** The [preview](../../apps/backend/app/forecasting/preview.py#L68-L111) correctly withheld the baseline. The component fell back to the latest visible row.

**R.2 case and fix** Cover loading, a valid baseline, an explicit null with stale history and a measurement on the origin day only. Treat a completed preview as authoritative. Show older measurements separately as historical context if needed. With no baseline, keep percentage change and saving unavailable. No model change is required.

### 04. Partial forecasts and all-horizon requests have different contracts

Build 100 consecutive complete UTC days ending 2025-04-30, each with a distinct record ID, 75 kg, 2,000 kcal intake, 2,200 kcal expenditure, 5,000 steps, 40 active minutes and seven hours of sleep. Use a 2025-05-01 origin, no estimated values, no imputation and Ridge with calibration disabled.

| Horizon in days | Measured training pairs | Preview |
| ---: | ---: | --- |
| 7 | 85 | 75 kg |
| 14 | 78 | 75 kg |
| 30 | 62 | 75 kg |
| 90 | 2 | Insufficient |

[WeightRegression.predict](../../apps/backend/app/forecasting/regression.py#L150) returned insufficient for the entire four-horizon model request because the 90-day fit needed 60 pairs. The seven-day request alone was ready. [Scheduling](../../apps/backend/app/forecasting/schedule.py#L82-L103) uses the partial preview for regression. It retains the three usable horizons. [Comparison](../../apps/backend/app/forecasting/comparison.py#L39-L68) requests individual horizons.

**R.2 case** Pin both contracts, including the reason, target dates, model version and input cutoff. In R.7 share the single-horizon calculation and make each caller's aggregation policy explicit. Check [walk-forward evaluation](../../apps/backend/app/forecasting/backtest.py) separately before altering how unavailable origins count.

[Dashboard readiness](../../apps/frontend/src/readiness.ts#L9-L43) reported `met: true` on 60 otherwise complete rows with all active minutes missing. [Predictors](../../apps/backend/app/forecasting/regression.py#L35-L65) require four observations per weekly signal plus weight history. Keep the [provisional wording](../../apps/frontend/src/Quality.tsx#L110-L126) and use actual model reasons for forecast availability.

### 05. A compatible candidate can still differ in preparation

[compatible](../../apps/backend/app/meals/matching.py#L67-L98) allowed grilled chicken breast against roasted chicken breast and boiled rice against steamed cooked rice. It rejected cooked rice against fried cooked rice. Passing the filter only makes a candidate eligible. [Saved matches](../../apps/backend/app/meals/resolution.py#L55-L117) can bypass fresh ranking for a matching term and preparation.

**R.2 case** Test candidate eligibility separately from automatic selection. Include wood ear versus black beans, bean curd skin versus potato skin, raw versus cooked and a stale saved choice. Verify the original suggestion, selected food ID, portion and provenance after editing. In R.4 distinguish an accepted substitute from an exact match. Keep manual selection available and restrict automatic reuse to explicit equivalents.

### 06. Meal drafts span several owners

[MealLogger](../../apps/frontend/src/MealLogger.tsx#L142-L192) replaces rows by object identity during asynchronous matching. [FoodReview](../../apps/frontend/src/FoodReview.tsx) owns eleven state hooks. [mealSession](../../apps/frontend/src/mealSession.ts) assembles the final photo offsets. [dishGroups](../../apps/frontend/src/dishGroups.ts#L48-L88) mixes grouping, requests and draft conversion. A late result after an edit or removal needs a defined outcome.

[Google sign-in](../../apps/backend/app/google_auth.py#L157) intentionally replaces the prior session. [GoogleAccount](../../apps/frontend/src/GoogleAccount.tsx#L93-L126) can stop rendering [its children](../../apps/frontend/src/main.tsx#L265-L270) on a status error or sign-out. That can unmount an in-memory draft. This risk was inferred from the component tree. No real session was interrupted.

**R.2 case** Delay a lookup, edit or remove a row, then complete the old request. Retry one failed photo and delete a middle photo. Verify stable IDs, offsets, consent, no stale overwrite and one save. Separately simulate a transient status failure and confirmed session expiry.

**Change** Give one reducer ownership of the local draft, keyed by photo ID, row ID and request version. Keep server state in TanStack Query. Isolate requests from grouping and serialization. Treat transient errors and lost authorization separately. Clear private drafts on sign-out or dataset change and keep photos out of persistent browser storage.

### 07. Shared database access belongs outside measurement routes

[Meal routes](../../apps/backend/app/meals/routes.py#L12), [resolution](../../apps/backend/app/meals/resolution.py#L18) and [nutrition](../../apps/backend/app/nutrition.py#L14) import database access from [measurement routes](../../apps/backend/app/measurements/routes.py#L23-L29). The helper yields a [MeasurementStore](../../apps/backend/app/measurements/store.py#L15-L29) that also checks database identity, resolves ownership and locks for writes. Moving just the connection code could lose those safeguards.

**R.3 change** First update the engine overrides in [test fixtures](../../apps/backend/tests/conftest.py). Extract the existing transaction and owner checks into a shared database module. Keep the revision query constraint in HTTP code. Test wrong-dataset rejection, rollback, stale revision conflicts, ownership and write locking. Keep provider calls outside the write transaction. Preserve the final authorization recheck in [Fitbit sync](../../apps/backend/app/fitbit_sync.py#L145-L185).

### 08. Forecast history needs a concurrency test

The [worker](../../apps/backend/app/forecasting/scheduler.py#L34-L42) explicitly uses repeatable read. [Manual analytics](../../apps/backend/app/analytics.py#L172-L236) uses [default connections](../../apps/backend/app/db.py). [History loading](../../apps/backend/app/forecasting/history.py#L63-L78) involves multiple statements. A shared logical cutoff alone cannot guarantee that two statements see the same commits. No inconsistent saved forecast was demonstrated.

**R.2 case** Use two connections and a synchronization barrier. Start a revision eligible at the cutoff, begin the reader, then commit the writer between reader statements. Check the input IDs, values, cutoff and archive as one unit. Also test a revision strictly after the cutoff. Decide on an explicit snapshot policy only after observing both paths. Preserve chronological evaluation, immutable prior runs and the worker's single-writer guard.

### 09. Meal receipts and daily totals break ties differently

In a rollback-only Demo transaction, add a lunch at 2024-12-31 12:00 UTC with one 50 g item at 100.01 kcal per 100 g. The unrounded energy is 50.005 kcal. [Meal totals](../../apps/backend/app/meals/store.py#L48-L53) gave 50.00 using Decimal half-even. [Daily meal SQL](../../analytics/dbt/models/intermediate/int_daily_meals.sql#L7-L10) gave 50.01 using PostgreSQL numeric rounding. The fixture was absent after rollback.

**R.9 decision** Agree on a tie rule and aggregation grain. Retain full source precision and round once at the documented grain. Test a half tie, multiple items, multiple meals and an explicit daily zero. Preserve [nutrient-level overrides](../../analytics/dbt/models/intermediate/int_daily_nutrition.sql) and [revision selection](../../analytics/dbt/models/staging/stg_current_records.sql). Review a change to historical totals separately from reorganizing SQL.

### 10. Measure history costs before changing storage

[Forecast persistence](../../apps/backend/app/forecasting/persistence.py#L40-L48) retains input history for reproducibility. [Accuracy reporting](../../apps/backend/app/forecasting/accuracy.py) returns the selected horizon's history. [Dashboard loading](../../apps/frontend/src/health.ts#L47) also uses weekly data for bounds. These costs can grow. No production slowdown was measured.

**Next measurement** Generate one and five years of fictional history. Capture archive bytes per run, report response bytes, query plans and response time using identical requests. Verify archived forecasts can still be reproduced before considering pagination, indexes or snapshot deduplication.

## Delivery order and exit checks

| Phase | Deliverable | Exit check |
| --- | --- | --- |
| R.2 | Convert the probes above into repeatable synthetic tests. Start with 01 through 04. | Characterize current results. Pair each corrected expectation with its fix. Tests require no external accounts. |
| R.3 | Extract shared transaction and HTTP dependencies. | Existing response schemas, owner checks and rollback semantics are unchanged. |
| R.4 | Separate recognition, candidate filtering, selection, nutrient lookup and optional estimates. Bring lookup failure reasons forward from R.8. | One provider failure preserves other items. Only confirmed portions reach storage. |
| R.5 | Consolidate meal draft transitions and isolate async effects. | Retry, edit, delete and save sequences preserve provenance and consent. |
| R.6 | Group frontend code by meals, forecasts, account and overview. Scope global styles as features move. | Demo and Personal navigation, keyboard use and narrow layouts pass an interaction check. |
| R.7 | Separate analytics routes from forecast orchestration. Share per-horizon calculations. | Baselines, partial results, input cutoffs and chronological scores match the fixtures. |
| R.8 | Apply stage-specific error handling and redacted diagnostics across providers. | Simulated failures give actionable messages without sensitive log content. |
| R.9 | Review SQL grain, provenance and rounding. | Compare rows before and after changes on both dbt targets. Document intentional differences. |
| R.10 | Update contracts and run the full regression and deployment checks. | Verify local and private origins, authentication redirects, mobile meal review and forecast history. |

Keep migration 0001's `schema_v1.py` frozen. Any later schema change needs a new migration and updated data documentation. Avoid changing model versions, forecast semantics or access rules during file moves.

## Verification ledger

Follow [setup and verification](SETUP.md) from the repository root. This run used isolated Compose project `trajectory-audit-r1-54db903` with API port 18364 and dashboard port 15364. Use a fresh project and free ports when repeating the checks.

| Check | Observed result |
| --- | --- |
| `docker compose config --quiet` and `docker compose up -d --build --wait` | Passed |
| dbt build at startup | Demo 42 passed, Personal 42 passed, no warnings or errors |
| `docker compose run --rm --no-deps --build test` | Ruff, format and mypy passed. 198 pytest cases passed. |
| `npm.cmd --prefix apps/frontend test` | 36 tests passed in eight files |
| `apps/frontend/node_modules/.bin/tsc.cmd --noEmit -p apps/frontend/tsconfig.json` | Passed |
| Isolated HTTP and database checks | Both databases at revision 0009. Demo returned 365 daily rows. Personal daily request without a session returned 401. Personal had zero raw source records. |
| Cleanup | Stopped the named Compose project and retained its volumes. |

The individual probes above were temporary experiments outside the committed suite. R.2 should make them repeatable. No coverage percentage was measured. Browser interaction, mobile usability, live OAuth, external providers, private deployment, concurrency and long-history performance remain unverified in this audit. No personal records, photographs or live provider requests were needed. No application, API, schema or deployment changes were made.
