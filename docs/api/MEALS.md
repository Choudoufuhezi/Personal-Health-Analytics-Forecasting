# Confirmed meal API

Use [Swagger](http://127.0.0.1:8000/docs) on the local API. Reads default to demo. Specify dataset=demo or dataset=personal on writes. Personal access always requires the local Google owner session. The CRUD routes take confirmed food snapshots as input and make no external requests. See [photo analysis](#photo-analysis) for the separate preview workflow.

| Method | Path | Behaviour |
| --- | --- | --- |
| POST | /api/v1/meals | Create a meal. Returns 201. Supply an Idempotency-Key UUID for safe retries. |
| GET | /api/v1/meals | Current meals ordered by descending consumption time, then stable ID. Optional inclusive start and end filter local dates. Limit defaults to 50 (1 to 100), offset defaults to 0. |
| GET | /api/v1/meals/{meal_id} | Current snapshot, or 404 if absent or deleted. |
| PUT | /api/v1/meals/{meal_id} | Replace all confirmed items with expected_revision. Returns 200 and a new revision. |
| DELETE | /api/v1/meals/{meal_id} | Supply expected_revision. Returns 204 and retains prior revisions. |

## Example

This fictional POST writes to demo. Substitute your own UUID for each new submission.

```http
POST /api/v1/meals?dataset=demo
Idempotency-Key: 4977a3a8-acd0-443f-9262-847b6e9b67ad
Content-Type: application/json

{
  "consumed_at": "2025-01-02T02:00:00Z",
  "zone": "America/Vancouver",
  "meal_type": "dinner",
  "items": [
    {
      "food_name": "Sample soup",
      "confirmed_weight_g": 150,
      "energy_kcal_100g": 120,
      "protein_g_100g": 8,
      "fat_g_100g": 0
    }
  ]
}
```

The local day is 2025-01-01. The meal provides 180 kcal and 12 g of protein. Fat is zero and carbohydrate is unknown. Decimal values are returned as strings. Use id as the stable meal_id. Each save changes record_id and increments revision. For example, PUT the edited input to /api/v1/meals/{meal_id}?dataset=demo&expected_revision=1. Send only input fields. The server computes positions, dates, item amounts and totals.

## Validation and history

- Supply an ISO timestamp and IANA zone. An explicit offset fixes the instant. Local timestamps in a daylight-saving gap or overlap require correction or an offset. Meal types are breakfast, lunch, dinner, snack and other.
- Submit 1 to 100 items. Each needs a food name, 0.01 to 10000 grams (two decimal places maximum) and one or more nonnegative per-100-g amounts. Missing amounts remain unknown for the whole meal. Round totals to two decimals after summation. For USDA matches include both fdc_id and retrieved_at with an offset. The service does not independently verify submitted values against USDA.
- Optional estimation includes provider, model, optional model_version, estimated_at with offset and analysis containing items and uncertainties. Each suggestion has food, low_g, high_g and alternatives. Use a unique zero-based suggestion_index on a confirmed item to reference the original suggestion. Manual additions omit it. A PUT preserves the original analysis even when omitted and rejects attempts to overwrite it. Resend desired item links with the full list.
- A repeated POST with the same key and original data returns the latest snapshot, or 404 after deletion. A different payload with the same key or a stale revision returns 409. Invalid input returns 422.
- The [daily analytics view](../analytics/ANALYTICS.md) aggregates current confirmed portions by local date. [Whole-day totals](NUTRITION.md) override individual fields. Do not submit a meal as a replacement daily total.

## Photo analysis

Use the same browser host for Google login and API calls. All five routes require the owner session and dataset=personal. Demo never calls external providers. Configure the [vision service and USDA key](../integrations/MEAL_PREVIEW.md) in the root .env and recreate the API after changes. In containers, loopback points to the API container itself. Custom external endpoints require HTTPS.

| Request under /api/v1/meals | Input | Result |
| --- | --- | --- |
| GET /vision?dataset=personal | None | Configured provider, destination and model. Show these before asking for consent. |
| POST /analyze?dataset=personal&consent=vision | Raw image/jpeg or image/png bytes | An estimation object ready for the meal API. No USDA lookup. |
| POST /foods/estimate?dataset=personal&consent=nutrition | {"query":"cooked bean curd skin"} | Text-only draft with provider, model, estimated_at, food_name and estimate (per 100 g plus assumptions). |
| POST /foods/search?dataset=personal&consent=usda | {"query":"cream"} | Up to five SR Legacy matches with fdc_id and food_name. |
| POST /foods/preview?dataset=personal&consent=usda | {"fdc_id":168878,"confirmed_weight_g":150,"suggestion_index":0} | Selected food snapshot in item plus computed amounts. The ID illustrates cooked rice. |

Send the photo as a binary body without a multipart envelope. In a browser, after the user approves sharing the photo:

```js
const response = await fetch('/api/v1/meals/analyze?dataset=personal&consent=vision', {
  method: 'POST',
  headers: { 'Content-Type': file.type },
  body: file,
})
if (!response.ok) throw new Error('Photo analysis failed')
const estimation = await response.json()
```

The API accepts a still image up to 10,000,000 bytes and 25 megapixels. It removes metadata, corrects orientation and scales to a maximum side of 1536 pixels in memory. Visible content goes to the configured provider. Review its terms and costs. The API does not save a photo or meal during preview.

### Multiple photos in one meal

Analyze each photo independently with the existing endpoint. Keep the original zero-based suggestion_index local to the individual photo for USDA previews. On final submission concatenate items and uncertainties separately in photo order. The saved suggestion_index is the local index plus the number of suggestions in all preceding photos, including suggestions that were skipped. Manual foods have no index. Use a single meal POST and the same idempotency key for retries.

For two to six photos, include estimation.analysis.photos in that same order. Each entry contains provider, model, model_version, estimated_at, item_count and uncertainty_count. Counts must cover both arrays exactly, with at most 20 entries of each kind per photo. Top-level provider and timestamp metadata describe the first photo. Single-photo submissions keep their original shape. The existing JSONB snapshot holds all analysis metadata. No files or filenames are persisted. The meal still accepts at most 100 confirmed foods.

Review estimation.analysis.items. If alternatives are present, show each food and its own gram range and request a choice. Ask separately before sending approved food terms and IDs to USDA. Only the selected ID goes to the detail service. Grams and zero-based suggestion_index stay local. Omit suggestion_index for manual additions. The preview returns exact decimal strings or nulls. Use the returned item objects and the original estimation in the [confirmed POST](#example) only after review. The [dashboard](../development/DASHBOARD.md#log-a-meal) proxy exposes these preview paths plus GET and POST on /api/v1/meals.

When no USDA option fits, request an estimate explicitly. Only the reviewed description goes to the configured vision provider. The estimate does not save a record. Show the assumptions and four nutrient values before acceptance. For an accepted portion, submit the four per-100-g values with confirmed_weight_g, nutrition_source=ai_estimated and ai_nutrition containing provider, model, estimated_at, assumptions and confirmed=true. Leave fdc_id and retrieved_at null. Keep the original photo suggestion_index when applicable. This is a user assertion, not independent verification of the figures.

Migration 0007 derives nutrition_source independently for each portion (usda for an FDC ID, ai_estimated for confirmed model nutrition, manual otherwise). Older rows retain their values. The meal-level estimation still describes photo recognition only. staging.int_daily_meals counts AI portions in ai_estimated_items. They contribute to totals like other reviewed items. Daily overrides continue to take precedence.

Missing login returns 401. Oversize uploads return 413, unsupported types 415, and missing consent, invalid input or unreadable images 422. Rate limiting returns 429. Upstream rejection or malformed output returns 502, missing vision configuration 503 and timeouts 504. No automatic retry or fallback occurs.
