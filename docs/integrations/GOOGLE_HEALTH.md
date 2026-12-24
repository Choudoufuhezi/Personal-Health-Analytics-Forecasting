# Fitbit Air via Google Health

After [Google sign-in and consent](GOOGLE_LOGIN.md), choose **Personal > Sync Fitbit** to import completed days. Consent alone imports nothing. There is no scheduler.

Local operators can use the saved grant from the API container.

```sh
docker compose exec -T api python -m app.fitbit_sync
docker compose exec -T api python -m app.fitbit_sync --backfill
docker compose exec -T api python -m app.fitbit_sync --backfill --weight-only
```

The first command reads the last seven completed days and catches up from the previous successful end for each granted stream. The second rereads the last 90 completed days. The third limits the 90-day read to weight, leaving the activity and sleep checkpoints unchanged. Each checkpoint describes the latest successful request range. Use Coverage for actual data availability.

## Can we retrieve the previous 90 days?

Yes, if the account contains those records and the user grants the relevant permissions. [Google's historical read policy](https://developers.google.com/health/data-management) includes data from before authorization and imposes no overall read lookback cap. Per-request limits still apply. A successful response does not establish 90 days of wear, sync or coverage for every metric.

Use the stable Google Health API v4 and Google OAuth 2.0. The [API overview](https://developers.google.com/health/about) dates the shutdown of Fitbit Web API and Fitbit OAuth to 2026-11-02. Do not build a legacy fallback.

## Access and cost

1. Follow [Cloud and OAuth setup](https://developers.google.com/health/setup). Enable Google Health API in a development project, configure an External audience in Testing, and add the personal Google Account linked to Google Health. Workspace accounts cannot authorize these records. There is no isolated provider sandbox.
2. For the FastAPI flow, register a web client with an exact local callback URI. Use a server-side authorization code exchange, validate state, request offline access and keep tokens out of browser storage, URLs in logs and Git. Follow [Google's web server flow](https://developers.google.com/identity/protocols/oauth2/web-server).
3. Request only the enabled [read scopes](https://developers.google.com/health/scopes). Append each suffix below, including its leading dot, to `https://www.googleapis.com/auth/googlehealth`. Record the actual grants. A denied scope disables only its metrics.

| Key | Suffix | When to ask |
| --- | --- | --- |
| A | `.activity_and_fitness.readonly` | Daily activity |
| S | `.sleep.readonly` | When sleep is enabled |
| H | `.health_metrics_and_measurements.readonly` | Weight readings only |

External Testing refresh tokens for these scopes [expire after seven days](https://developers.google.com/identity/protocols/oauth2#expiration). Plan reauthorization for the pilot. Before promising unattended sync, verify publishing status and applicable verification requirements. Never store a refresh token in a health payload. Stop polling on revocation and offer local data removal separately.

[Default quotas](https://developers.google.com/health/rate-limits) are 300 requests/minute per user, 120,000/minute and 86.4 million/day per project. Unverified apps have additional limits of 100 users and 2.5 requests/second per user. Start at one request/second per user. Quotas do not establish pricing. No per-call tariff was confirmed in the reviewed material. Check billing and any review costs in the project before enabling paid services.

## Provider reads and data model

Base path: `https://health.googleapis.com/v4/users/me/dataTypes/{type}/dataPoints`. The following operations are defined in the [endpoint guide](https://developers.google.com/health/endpoints).

| Operation | HTTP relative to base | Purpose |
| --- | --- | --- |
| list | GET base | Inspect individual source records. Overlaps can occur. |
| reconcile | GET base + `:reconcile` | Read reconciled records for supported types. |
| dailyRollUp | POST base + `:dailyRollUp` | Read local calendar totals or summaries. |
| rollUp | POST base + `:rollUp` | Read fixed-duration windows for supported types. |

The [device compatibility table](https://developers.google.com/health/data-types) lists Fitbit Air for these types. Storage resolution is not a sampling guarantee. Units follow the [v4 message definitions](https://developers.google.com/health/reference/rpc/google.devicesandservices.health.v4). Destinations refer to the [data dictionary](../database/DATA_DICTIONARY.md).

| Type | Scope | Read and grain | Destination or future use |
| --- | --- | --- | --- |
| `steps` | A | dailyRollUp, 1-minute source | Parse `steps.countSum` as integer into `activity_daily.steps`. |
| `distance` | A | dailyRollUp, 1-minute source | Divide millimetre sum by 1,000 for `distance_m`. |
| `total-calories` | A | dailyRollUp, 1-minute source | Total kcal into `energy_kcal`. Do not add active energy again. |
| `active-minutes` | A | dailyRollUp by activity level | Sum moderate and vigorous minutes and multiply by 60 for `active_seconds` when reported. Keep zone minutes distinct. |
| `weight` | H | reconcile, individual samples | Convert weightGrams to measured weight_kg in body_measurements. |
| `sleep` | S | reconcile, one session including naps | Map start and end to `sleep_sessions`. Convert `summary.minutesAsleep` to seconds when present. |
| `exercise` | A | reconcile, one workout | Future workout table. Avoid adding workout totals to daily activity. |
| `daily-resting-heart-rate`, `daily-heart-rate-variability` | H | reconcile, daily | Future daily vitals with explicit metric and unit. |
| `heart-rate`, `heart-rate-variability` | H | reconcile, 1-second and 5-minute storage respectively | Future timestamped samples. Do not substitute a daily mean for resting heart rate. |

The [sleep guide](https://developers.google.com/health/data-types/sleep) distinguishes stages and overlapping short awakenings. Keep summary duration as supplied. Defer stage ingestion until a child table can represent those intervals. Use the [energy guide](https://developers.google.com/health/data-types/calories) and [vitals guide](https://developers.google.com/health/data-types/vitals) when adding further metrics.

## Seven-day pilot

Example request for seven completed local days, December 1 through 7. Dates are illustrative. Send a bearer token in the authorization header at runtime.

`POST https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints:dailyRollUp`

```json
{
  "range": {
    "start": {"date": {"year": 2026, "month": 12, "day": 1}, "time": {"hours": 0}},
    "end": {"date": {"year": 2026, "month": 12, "day": 8}, "time": {"hours": 0}}
  },
  "windowSizeDays": 1,
  "dataSourceFamily": "users/me/dataSourceFamilies/all-sources"
}
```

Trajectory uses Google's combined view. It may include phone, manual and multiple device records. Never add the wearable-only view to it. Daily totals and sleep summaries can differ from the Fitbit app. Keep the values returned by Google. See [source filtering and aggregation](https://developers.google.com/health/aggregate-data).

For [weight](https://developers.google.com/health/data-types), send GET to the [reconcile endpoint](https://developers.google.com/health/reference/rest/v4/users.dataTypes.dataPoints/reconcile) in seven-day windows. Convert each local midnight to UTC independently for the [physical time filter](https://developers.google.com/health/filters). Use weight.sampleTime.physicalTime as the observation instant. Keep only the point identity, timestamp and grams from each sample. Exclude notes and device metadata. The existing body mart calculates daily medians across measured observations. Manual, CSV and Google entries are separate sources, so avoid entering the same reading twice.

The sync keeps local corrections and deletions. Identical Google points are ignored and changed values under the same dataPointName become new revisions. A missing point does not imply deletion. Granting access does not guarantee the account contains synced weights. A successful empty read returns zero counts.

For sleep, send GET to the sleep reconcile path with the same family and a URL-encoded filter. Use the wake date, including sessions begun before the window.

```text
sleep.interval.civil_end_time >= "2026-12-01" AND sleep.interval.civil_end_time < "2026-12-08"
```

## Backfill and ongoing sync design

- Use half-open local dates. End at today's midnight. [Aggregation limits](https://developers.google.com/health/aggregate-data) allow 90 days for steps and distance, 14 for total calories, active minutes and heart-rate aggregates. A fresh 90-day request therefore needs one steps window and seven total-calorie windows (six of 14 days and one of six), before retries. These limits do not describe sleep session pagination.
- Follow every `nextPageToken` with the same range, filter and family. Commit all granted streams and their checkpoints together after every window succeeds. Retry 429 and transient 503/504 reads with bounded exponential backoff and jitter. Refresh once on 401, then require reconnection if needed. Surface missing grants separately from missing observations.
- Poll on demand and re-read the last seven days to catch late changes. Offer explicit older reconciliation. Use local dates for daily keys and stable provider IDs for sessions when available. Compare normalized values, ignore repeats and append revisions for changes. Never infer deletion from a partial page, a denied permission or a transient empty result.
- Store actual ingestion time separately from event time. Yesterday's measurement imported today cannot enter yesterday's live forecast. Report coverage by metric, including absent days, true zeros and unresolved timestamps.

## Publication and limitations

The API collects all pages before opening the write transaction. It checks the account, permissions, profile timezone and previous run again. Activity fields merge by local date. Missing fields preserve earlier values. Sleep uses provider session IDs and keeps stages in the raw payload. A missing session does not remove a previous record. Provider deletions and changes outside the requested period need separate review.

The [schema](../database/ERD.md) stores a digest of the account identifier with each stream checkpoint. Grants remain outside analytics. Keep tokens and real responses out of fixtures. Review [Google's health research policy](https://developers.google.com/health/policies/health-api-user-data-and-research-policy) before recruiting participants or repurposing records.
