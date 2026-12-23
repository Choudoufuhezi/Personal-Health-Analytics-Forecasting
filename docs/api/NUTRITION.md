# Daily nutrition

Each local date has one set of **whole-day totals**. Enter a day's aggregate once. Replacing it with the next meal would discard the earlier totals from the current view. Use [daily analytics](../analytics/ANALYTICS.md) to read a date range and [Swagger](http://127.0.0.1:8000/docs) to try the routes locally.

| Method under /api/v1/nutrition/{YYYY-MM-DD} | Behaviour |
| --- | --- |
| GET | Defaults to demo. Returns the current record or 404 with the latest X-Revision header (zero for a new day). |
| PUT | Requires dataset and expected_revision. Creates or fully replaces the day. Returns 200 and the saved revision. |
| DELETE | Requires dataset and a positive expected_revision. Appends a deletion and returns 204 with the new X-Revision. |

Use demo or personal explicitly on writes. Read the day first. Use the returned revision for a replacement or the X-Revision from a missing day to create or restore it. Concurrent writes with an outdated revision return 409. Reload before submitting again. Deletion hides earlier versions and preserves the audit history.

## Fictional example

On an untouched demo, 2025-01-08 has no nutrition entry. This example **writes to demo**. After a previous edit, read the day first and adjust the revision.

```http
PUT /api/v1/nutrition/2025-01-08?dataset=demo&expected_revision=0
Content-Type: application/json

{
  "zone": "America/Vancouver",
  "energy_intake_kcal": 2100,
  "protein_g": 110,
  "carbohydrate_g": 235,
  "fat_g": 80,
  "reported_expenditure_kcal": 2300
}
```

The path is the local calendar day in the supplied IANA zone. Provide at least one nonnegative, finite total with up to eight integer and two fractional digits. Omitted or null amounts are unknown. Explicit zero counts as observed. Unknown keys or invalid values return 422. The entry endpoint serializes decimal amounts as strings. Analytics returns numbers.

The optional reported expenditure is **total daily expenditure including resting energy**. The selected activity record takes precedence if it provides a total, even zero. The two values are never added. Inspect expenditure_origin in the daily result to see which was used. Macros do not automatically populate energy intake.

For a read-only example, compare [the original totals](http://127.0.0.1:8000/api/v1/nutrition/2025-01-01?dataset=demo) with [the combined daily result](http://127.0.0.1:8000/api/v1/analytics/daily?dataset=demo&start=2025-01-01&end=2025-01-01). The fictional sample has 2,027 kcal intake and 1,992 kcal expenditure, yielding a signed difference of +35 kcal.

## Meal storage (migration 0004)

[Meal revisions](../database/DATA_DICTIONARY.md#appmeals) are separate from this daily API. Use the [meal API](MEALS.md) for confirmed meals. The dashboard reads analytics views that combine both sources. GET on this route returns only explicit whole-day records. Never PUT individual meals here.

Daily analytics prefers a current explicit daily intake or macro over its corresponding meal sum. For each field without an explicit total, use confirmed items only when every included item has that field. Never add a manual day to a meal sum. Coverage counts days with known values. It cannot detect unlogged meals.

## Scope

The [meal preview](../integrations/MEAL_PREVIEW.md) uses a configurable vision provider, runs separately from these routes and does not submit its estimates.

Only enter complete totals for the fields you know. The service cannot determine whether all meals were logged. It does not infer missing values, process food photos, import nutrition CSVs or estimate future weight. The body CSV endpoint remains specific to body measurements.
