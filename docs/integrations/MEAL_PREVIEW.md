# Meal photo experiment

This local command estimates one meal. It does not connect to PostgreSQL or change the dashboard. Use a fictional or weighed test dish without people or identifying details. The camera cannot reliably reveal oil, ingredients or weight.

## Run from the repository root

With Python 3.12 and uv, install the locked backend dependencies and try an offline arithmetic example.

```powershell
uv sync --directory apps/backend --locked --no-install-project
Push-Location apps/backend
.\.venv\Scripts\python.exe -m app.meal_preview --demo
.\.venv\Scripts\python.exe -m app.meal_preview --manual
Pop-Location
```

The manual path asks permission to contact [USDA FoodData Central](https://fdc.nal.usda.gov/api-guide/). Use English search terms, select the closest preparation and enter edible grams. Add further foods as needed. The public DEMO_KEY is rate limited. Set FDC_API_KEY in the process environment for your own quota.

## Review a photo

Choose one vision provider in the repository root .env (see .env.example). Process variables take precedence. Keep credentials out of version control. Manual and demo modes require no vision model.

| VISION_PROVIDER | VISION_MODEL | Credentials and destination |
| --- | --- | --- |
| gemini (default) | Gemini model ID, falls back to GEMINI_MODEL | GEMINI_API_KEY for Google. Google sign-in credentials cannot be used here. |
| openai | OpenAI model ID | OPENAI_API_KEY for https://api.openai.com/v1 only. Leave VISION_BASE_URL empty. |
| openai_compatible | Model ID served by your deployment | VISION_BASE_URL including the API prefix. VISION_API_KEY is optional for servers without authentication. |

For example, to use a compatible local server, replace the example model with a deployed model.

```dotenv
VISION_PROVIDER=openai_compatible
VISION_MODEL=your-local-vision-model
VISION_BASE_URL=http://127.0.0.1:11434/v1
VISION_API_KEY=
```

Custom servers must accept [Chat Completions image inputs](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) and [strict JSON schema output](https://developers.openai.com/api/docs/guides/structured-outputs). The client appends /chat/completions. Use HTTPS except for loopback. If overriding a custom URL in the shell, supply the matching key there too. No automatic fallback sends photos to another provider. For Gemini check [image input](https://ai.google.dev/gemini-api/docs/image-understanding) and [structured output](https://ai.google.dev/gemini-api/docs/structured-output) support. Review your provider's terms and costs first.

```powershell
Push-Location apps/backend
.\.venv\Scripts\python.exe -m app.meal_preview --photo "C:\path\to\test-meal.jpg"
Pop-Location
```

1. Choose a still JPEG or PNG up to 10 MB and 25 megapixels. The command corrects orientation, limits the longest side to 1536 pixels and re-encodes without original metadata in memory. Visible image content remains. Only an explicit y sends the image and food prompt to the displayed destination.
2. Review guesses, portion ranges and unresolved ingredients. A separate y enables USDA lookups. For a clear identification, press Enter to search the suggestion or type a correction. When an item has alternatives, choose a number or type another food before any search for that item. A choice searches immediately. Type - to skip. Each interpretation has its own gram range. Only one can contribute to the meal. Portion uncertainty alone does not trigger this choice. Only the search text and selected ID go to USDA along with API authentication. Confirm the food and enter grams. Include overlooked foods and cooking oil manually.
3. Read the JSON in the terminal. It includes provider, requested model, model_version (the returned identifier or null, possibly an alias), the original analysis, selected SR Legacy IDs, retrieval times, nutrients per 100 g, portions and totals for reviewed items only. Unknown nutrients remain null through aggregation. No photos or results are written by the tool. Treat terminal history and redirected output as private.

## Recognition contract

Each item has food, low_g, high_g and a required alternatives array. Both providers now request dish groups. The adapter emits one row per counted portion, with dish metadata in detail. The CLI continues to review these rows individually. An empty array means no extra choice. Up to two distinct alternatives may each specify a food and an independent gram range. The model decides when the visual evidence is ambiguous. It may still miss a plausible alternative. The report keeps the full analysis alongside the reviewed items and confirmed weights.

## Planned USDA nutrient cache

The dashboard already [reuses confirmed matches](../api/MEALS.md#dish-review-and-batch-resolution) from recent Personal meal snapshots. A separate cache for arbitrary ID lookups remains planned. Cache nutrient details per 100 g locally by FoodData Central ID after the user selects a food. Keep the retrieval time, units and missing values. Reuse fresh entries across meals and refresh expired entries without changing previously confirmed meals.

Verify that a repeated selection skips the detail request, different IDs stay separate and failed requests never replace valid data. Food search, photos and personal portions remain outside this cache.

## Validation

Compare recognized items against a weighed recipe, record omissions, compare suggested ranges with measured grams and verify the selected cooked or raw preparation. Check ingredient totals against a label or independent reference. Repeat across several dishes before drawing conclusions about accuracy, latency or cost. This experiment excludes barcode lookup and mixed-dish decomposition beyond the proposed foods.

Never submit an individual meal to the [daily totals API](../api/NUTRITION.md). It replaces the entire day. A later meal ledger needs explicit confirmation, revisions and rules for reconciling existing daily totals.
