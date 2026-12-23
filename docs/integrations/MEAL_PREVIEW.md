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

Set GEMINI_API_KEY and GEMINI_MODEL in the local process environment. Choose a currently available [Gemini model](https://ai.google.dev/gemini-api/docs/models) supporting [image input](https://ai.google.dev/gemini-api/docs/image-understanding) and [structured output](https://ai.google.dev/gemini-api/docs/structured-output). Google sign-in credentials do not provide this key. Review [pricing and data use](https://ai.google.dev/gemini-api/docs/pricing) before opting in. Keep secrets out of source files and command history.

```powershell
Push-Location apps/backend
.\.venv\Scripts\python.exe -m app.meal_preview --photo "C:\path\to\test-meal.jpg"
Pop-Location
```

1. Choose a still JPEG or PNG up to 10 MB and 25 megapixels. The command corrects orientation, limits the longest side to 1536 pixels and re-encodes without original metadata in memory. Visible image content remains. Only an explicit y sends the image and food prompt to Google.
2. Review guesses, portion ranges and unresolved ingredients. A separate y enables USDA lookups. Edit each search before sending it, or type - to skip. Only the search text and selected ID go to USDA along with API authentication. Confirm the food and enter grams. Include overlooked foods and cooking oil manually.
3. Read the JSON in the terminal. It includes the original analysis, selected SR Legacy IDs, retrieval times, nutrients per 100 g, portions and totals for reviewed items only. Unknown nutrients remain null through aggregation. No photos or results are written by the tool. Treat terminal history and redirected output as private.

## Validation

Compare recognized items against a weighed recipe, record omissions, compare suggested ranges with measured grams and verify the selected cooked or raw preparation. Check ingredient totals against a label or independent reference. Repeat across several dishes before drawing conclusions about accuracy, latency or cost. This experiment excludes barcode lookup and mixed-dish decomposition beyond the proposed foods.

Never submit an individual meal to the [daily totals API](../api/NUTRITION.md). It replaces the entire day. A later meal ledger needs explicit confirmation, revisions and rules for reconciling existing daily totals.
