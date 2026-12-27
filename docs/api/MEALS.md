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

Use the same browser host for Google login and API calls. All preview routes require the owner session and dataset=personal. Demo never calls external providers. Configure the [vision service and USDA key](../integrations/MEAL_PREVIEW.md) in the root .env and recreate the API after changes. In containers, loopback points to the API container itself. Custom external endpoints require HTTPS.

| Request under /api/v1/meals | Input | Result |
| --- | --- | --- |
| GET /vision?dataset=personal | None | Configured provider, destination and model. Show these before asking for consent. |
| POST /analyze?dataset=personal&consent=vision | Raw image/jpeg or image/png bytes | An estimation object ready for the meal API. No USDA lookup. |
| POST /foods/resolve?dataset=personal&consent=matching | JSON object with 1 to 20 suggestions in `items` | One result per input, in order. Use `consent=matching_and_nutrition` only with explicit permission for AI nutrition. |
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

### Dish review and batch resolution

Both vision adapters request dishes. A whole dish supplies one portion. A decomposed dish supplies only ingredients. The API flattens those portions into `analysis.items` to preserve existing indexes. Each new suggestion has `detail` with a photo-local `dish_index`, `dish_name`, `basis` (whole or ingredients), `canonical_name`, `preparation`, up to two `search_terms` and `impact_kcal`. Impact is a rough difference between interpretations used only for ordering questions. Old suggestions without detail still support manual review.

After disclosing the destinations, post the suggestions to `/foods/resolve`. A corrected alternative should supply its own food and gram range, an empty alternatives array and no inherited detail. Map results back to original indexes when submitting a subset. The four possible sources are as follows.

- `library` returns a previously confirmed USDA item for the same normalized food and preparation. The API reads the latest 100 active Personal meals, accepts complete linked USDA snapshots retrieved within 90 days, and retains their original retrieval times.
- `usda` returns a new SR Legacy item. Up to two searches per food send terms to USDA. Only compatible candidates enter selection. Unique exact names bypass ranking. Otherwise the configured model receives food descriptions, preparation and candidate names and IDs in a text batch. An ID must belong to that food's filtered set. USDA detail must match the ID, name and dataset and provide all four nutrients. Neither the image nor grams are sent to USDA.
- `ai` returns a `draft` with provenance and assumptions, only with nutrition consent. Unmatched food descriptions and preparation go to the configured model in one text request. No image is resent. The manual `/foods/estimate` path remains available.
- `review` means there is no usable result. Missing nutrients remain unknown. Resolve or remove these entries before saving. An empty search, rate limit, timeout or incomplete nutrient record can produce the same per-item response. Keep successful items when retrying a subset.

The starting portion is the midpoint of the new range. Only the final [meal POST](#example) saves confirmed items. Retain the original estimation and use the actual grams eaten. AI portions require the four per-100-g values, `nutrition_source=ai_estimated`, and `ai_nutrition` with provider, model, estimated_at, assumptions and confirmed=true. Leave fdc_id and retrieved_at null. Values remain unverified.

Migration 0007 derives nutrition_source independently for each portion (usda for an FDC ID, ai_estimated for confirmed model nutrition, manual otherwise). Older rows retain their values. The meal-level estimation still describes photo recognition only. staging.int_daily_meals counts AI portions in ai_estimated_items. They contribute to totals like other reviewed items. Daily overrides continue to take precedence.

Missing login returns 401. Oversize uploads return 413, unsupported types 415, and missing consent, invalid input or unreadable images 422. Rate limiting returns 429. Upstream rejection or malformed output returns 502, missing vision configuration 503 and timeouts 504. For the Gemini schema state limit, analysis returns 502 with the fixed detail `Vision schema too complex`. The Gemini wire schema omits range and length constraints. The API still enforces them on the returned data. Batch resolution handles provider failures per stage, preserving successfully matched items. Unresolved entries can receive an AI draft only with nutrition consent.
