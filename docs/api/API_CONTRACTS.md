# Local HTTP API · v0.0.3

The [dashboard](../development/DASHBOARD.md) consumes the existing profile and analytics GET routes. Its Compose proxy also serves Google authorization routes. Use the direct API port for writes.

See [analytics API](../analytics/ANALYTICS.md) for four read endpoints with inclusive date filters, source selection and coverage definitions. GET /api/v1/analytics/daily includes [rolling features](../analytics/ANALYTICS.md#daily-features) computed before applying the date range.

GET /api/v1/analytics/quality includes [missing intervals](../analytics/ANALYTICS.md#coverage-and-missing-intervals), their longest duration and the last observation within the selected range.

The [photo analysis endpoints](MEALS.md#photo-analysis) accept authenticated Personal previews through the dashboard proxy or direct API.

See [confirmed meals](MEALS.md) for per-meal reads, edits and deletion with revision checks.

## Personal access

All requests selecting dataset=personal require the local owner session, including reads, CSV uploads and writes through the direct API. Missing or expired sessions return 401. Demo remains available without login. See [Google setup](../integrations/GOOGLE_LOGIN.md).

| Method under /api/v1/google | Purpose |
| --- | --- |
| GET /status | Configuration flag, session flag, granted activity, sleep and weight permissions, dashboard URL |
| POST /login | Start OpenID Connect for the configured owner |
| POST /connect | Request optional read-only Google Health grants for that owner |
| GET /callback | Consume a single-use authorization response and redirect to the dashboard |
| POST /logout | End the local session |
| POST /sync | Import activity, sleep and weight readings through yesterday for granted streams into Personal. Requires sign-in and the configured dashboard Origin. No body or dataset parameter is needed. |
| POST /disconnect | Revoke the saved Google grant while retaining local history |

The sync response includes through (inclusive date) and streams keyed by activity, sleep or weight. Each stream has start, added, changed and unchanged counts. A 401 or 403 requires checking login or grants. A 409 indicates a conflicting sync or account. A failed upstream read returns 502 or 503 without publishing partial results.

Submit login and consent actions as browser forms from the configured dashboard origin. OAuth tokens never appear in JSON responses.

## Application routes

Base URL is `http://127.0.0.1:8000` by default. See the running [OpenAPI schema](http://127.0.0.1:8000/openapi.json) for the full request types.

| Method | Path | Result |
| --- | --- | --- |
| GET | /health | Process liveness, independent of PostgreSQL |
| GET | /api/v1/status | Database connectivity and current Alembic revision for both stores |
| GET | /api/v1/profile?dataset=demo | Selected local profile. Defaults to demo. |
| PUT | /api/v1/profile?dataset=demo | Full replacement. Requires an explicit demo or personal query parameter. |

Example replacement body for the demo profile

```json
{
  "display_name": "Example",
  "timezone": "America/Vancouver",
  "height_cm": 175,
  "hide_weight": false
}
```

The result includes the dataset and represents a decimal height as a JSON string. Missing fields reset to null name, Vancouver timezone, null height and visible weight. Use an IANA timezone and a positive height with at most two decimal places. Unknown fields, including owner IDs, fail validation with 422. Invalid hosts return 400 and mismatched browser origins return 403. Database errors return 503 without query details.

See [daily nutrition](NUTRITION.md) for GET, PUT and DELETE on /api/v1/nutrition/{day}, including whole-day intake, macronutrients and optional total expenditure.

See [body measurements and CSV](BODY_MEASUREMENTS.md) for the seven additional operations, request examples, idempotent retries and revision checks. External integrations remain planned.

## Internal forecast interface

[Weight model requests and outputs](../analytics/FORECASTING.md) are internal Python types. The internal `naive-v1` baseline uses the most recent measured daily median within seven completed days. The forecast-features endpoint still returns analytics inputs only. [Walk-forward scores](../analytics/BACKTESTING.md) are available from the internal Python runner and synthetic demo command. The read-only preview below is separate from saved runs.

### GET /api/v1/analytics/weight-preview

Supply dataset=demo, end=YYYY-MM-DD (inclusive history end) and optionally model=ridge or model=ols. The origin is end plus one local day. A date outside Demo history returns 422. For dataset=personal, sign in (401 otherwise). Omit end for a live preview through yesterday in the profile time zone. Earlier dates use revisions available at the following local midnight. Personal returns null error radii. A hidden weight profile returns 403. The response has origin, baseline_date, baseline_kg, model, penalty and points for 7, 14, 30 and 90 days. Each point includes horizon_days, target_date, pairs, missing_pairs, predicted_kg, change_kg, calibration_count, radius_kg, rank, condition, residual_rmse_kg and standardized coefficients. Missing evidence yields a reason and null projections. See [assumptions and limitations](../analytics/REGRESSION.md).

### GET and POST /api/v1/analytics/weight-forecasts?dataset=personal

A live Personal preview with at least one estimate includes a non-null `save_key`. POST JSON with only `model` (ridge or ols) and that `save_key`. The server rebuilds the live preview at transaction start and returns 409 if it no longer matches. Refresh before retrying. No client-supplied weights or cutoffs are accepted. Success returns 200 with id, cutoff_at, zone, model_version and the frozen preview (save_key null). Repeated saves of identical inputs and results return the original record.

GET returns the latest 30 manually saved runs in descending cutoff order. Both methods require an owner session (401), visible weight (403) and dataset=personal (422 for Demo). There is no update or delete route.

### GET /api/v1/analytics/forecast-accuracy

Requires `dataset=personal` or `dataset=demo`. Optional `horizon` defaults to 7 and accepts 7, 14, 30 or 90 days. Optional `source` defaults to scheduled. Manual saves use `source=manual` on Personal only. Invalid options return 422. Personal requires an owner session (401). A profile that hides weight returns 403.

Returns a list grouped by exact model version, with an empty list before the first attempt. Each entry includes `available` and `matched` metrics (n, mae_kg, rmse_kg, bias_kg), `intervals` grouped by nominal level (inside and total), and newest-first `history` with forecast cutoff, zone, target, kg values, interval, reason, status and shared-sample flag. Empty errors are null. See [scoring rules](../analytics/FORECASTING.md#accuracy-dashboard).

### GET /api/v1/analytics/forecast-status?dataset=personal

Requires a signed-in owner. Returns revision, local_date, zone, daily_at and today's scheduled attempts. Each attempt has model_version, cutoff_at, status, reason and horizons (saved point count). An empty array means no visible attempts, including when weight is hidden. The schedule reflects the profile clock. This endpoint never starts jobs. The dashboard compares revision, zone and date every 30 seconds while active and on focus to refresh Personal queries.

## Missing data and daily reviews

See [the feature and review contracts](../analytics/IMPUTATION.md) for GET /api/v1/analytics/forecast-features and GET or PUT /api/v1/nutrition/{day}/review. The daily response includes nutrition_logging_status.
