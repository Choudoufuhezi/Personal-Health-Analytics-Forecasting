# Local HTTP API · v0.0.3

The [dashboard](../development/DASHBOARD.md) consumes the existing profile and analytics GET routes. Its Compose proxy allows only these reads. Use the direct API port for writes.

See [analytics API](../analytics/ANALYTICS.md) for four read endpoints with inclusive date filters, source selection and coverage definitions.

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
