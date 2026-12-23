# Confirmed meal API

Use [Swagger](http://127.0.0.1:8000/docs) on the local API. Reads default to demo. Specify dataset=demo or dataset=personal on writes. Personal access always requires the local Google owner session. The service takes confirmed food snapshots as input. It makes no vision or USDA requests.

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
- The [daily nutrition API](NUTRITION.md) and current dashboard still use separate whole-day totals. Meal aggregation and photo upload remain pending. Do not submit a meal as a replacement daily total.
