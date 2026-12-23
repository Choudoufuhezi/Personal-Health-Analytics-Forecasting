# Trajectory · Input source feasibility

**Reviewed 2026-12-21.** This is a research note, not a list of deployed endpoints. No credentials, personal exports or device sessions were used. The [database design](../database/DATA_DICTIONARY.md) remains a proposal.

| Priority | Input | Recommended first test | Evidence still needed |
| --- | --- | --- | --- |
| 1 | Fitbit Air | [Read seven days of steps and sleep](GOOGLE_HEALTH.md), then backfill 90 days | Device attribution within combined Google totals |
| 2 | Huawei CH18 | Log a measurement manually, then compare with an Apple Health export | Whether this scale and app version share each field in the user's region |
| 3 | Apple Health | Parse a local XML export on Windows | Provenance, units and duplicate handling for a second export |
| 4 | Food photos and nutrition | Test a fictional meal and a known packaged product | Portion accuracy, provider cost, regional coverage and consent |

## Huawei CH18 and Apple Health

[Huawei Health Kit](https://developer.huawei.com/consumer/en/hms/huaweihealth/) supports authorized access to data Huawei makes available. This does not establish a direct CH18 endpoint, developer eligibility, automatic syncing to iOS or access to every body composition estimate. Keep manual entry and CSV available regardless of connector status.

[Apple documents an XML export](https://support.apple.com/en-ca/guide/iphone/iph5ede58c3d/27/ios/27). On the iPhone, open Health, tap the profile picture and choose **Export All Health Data**. Transfer the export privately to the local computer. The archive may contain unrelated sensitive history. A future Windows importer should stream only approved records and discard temporary copies. Direct authorized access via [HealthKit](https://developer.apple.com/documentation/healthkit) would require an Apple-platform component. A browser-only Windows dashboard cannot use that framework directly.

**Verification procedure**

1. Record a new weigh-in and its local timestamp in Huawei Health. Check which categories Huawei Health can write in the iPhone's Health permissions.
2. Look for the same reading in Health and inspect its source, then compare the exported XML record locally. Test weight, body fat percentage and lean mass separately. Never infer skeletal muscle mass from these fields.
3. Preserve source, time, unit and measurement method. Normalize weight to kg and body fat to percentage points according to the actual unit. Treat device-derived composition as estimated. Flag ambiguous duplicates against manual records.
4. Repeat the export after a second weigh-in. Confirm the first reading is unchanged and the new one appears once. If only weight arrives, allow a weight-only import and leave all other fields absent. If no record arrives, retain manual or CSV input.

## Meal photographs and nutrient lookup

[Gemini image input](https://ai.google.dev/gemini-api/docs/image-understanding) and [structured output](https://ai.google.dev/gemini-api/docs/structured-output) support a candidate-identification workflow. Schema validation cannot establish the ingredients or weight of a portion. Keep the model ID configurable and confirm current Flash availability before implementation.

- Default to manual entry. Before an optional cloud request, remove metadata, avoid identifiable content, show what will leave the device and obtain consent. Never attach the user's health history. Do not retain photos by default.
- Ask for candidate names, plausible portion ranges in grams and unresolved ingredients. Let the user edit and confirm the food, serving and database match. Keep the provider ID, retrieval time, unit basis and corrections.
- For generic foods, use [USDA FoodData Central](https://fdc.nal.usda.gov/api-guide/) with a server-side API key. Search via `/foods/search` and fetch a selected `/food/{fdcId}`. The standard quota is 1,000 requests per hour per IP. Demo keys have lower limits.
- For packaged products, try [Open Food Facts barcode lookup](https://openfoodfacts.github.io/documentation/docs/Product-Opener/v2/products/get-product-by-code/) via `GET /api/v2/product/{code}`. Check the package label, serving basis and missing fields. Review [attribution and reuse conditions](https://openfoodfacts.github.io/openfoodfacts-server/api/) before distributing combined datasets.
- Compute nutrients locally. For a value per 100 g, multiply by confirmed grams and divide by 100. Keep unknown nutrients null. A test portion of 150 g with 8 g protein per 100 g should produce 12 g protein.
- [Gemini pricing and data use](https://ai.google.dev/gemini-api/docs/pricing) vary by model and tier. For a token-priced model, multiply billed input and output tokens by their respective per-million rates and divide the sum by one million. Measure with non-personal samples before budgeting. No model, billing plan or per-meal cost has been verified for this project.

## Proposed internal interface boundaries

The [v0.0.2 local API](../api/BODY_MEASUREMENTS.md) now supports body entry, CSV import and CSV report retrieval. [Google Health sync](GOOGLE_HEALTH.md) is available on demand. Apple Health import remains planned. [Meal preview](MEAL_PREVIEW.md) is a standalone experiment.

| Local route | Responsibility |
| --- | --- |
| `POST /api/v1/body-measurements` | Validate units, timestamp and per-field methods, then return the committed revision. |
| `POST /api/v1/import/csv` | Return import counts and row-level issues. Replays must be idempotent. |
| `POST /api/v1/integrations/google/sync` | Start a bounded read for an already authorized connection. Return a run ID. |
| `GET /api/v1/ingestion-runs/{id}` | Show progress, data coverage and errors scoped to the active owner. |
| `POST /api/v1/import/apple-health` | Future local XML import with a type allowlist and size limits. |
| `POST /api/v1/meals/analyze` | [Owner-only photo analysis](../api/MEALS.md#photo-analysis). Only a separate confirmed save creates a meal. |

All adapters should enter the same [revision and quality pipeline](../architecture/DATA_FLOW.md). Introduce provider-specific storage only after verifying example payloads. Keep the demo database offline and use fictional fixtures for tests.
