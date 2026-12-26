# Trajectory dashboard · v0.0.4

Open **Accuracy** for [forecast evaluation](../analytics/FORECASTING.md#accuracy-dashboard). Select the horizon and model, then switch the plot between kg and signed error. Use Shared scores in history to audit the model comparison. Personal checks for new evaluations every minute while this tab is active. The dashboard's usual history range does not filter this view.

Start the [local stack](SETUP.md) and open [Trajectory](http://127.0.0.1:5173). The interface starts in Demo except when returning from [Google sign-in or consent](../integrations/GOOGLE_LOGIN.md). Personal requires a verified owner session. Use the dataset menu to switch to Personal. Use **Overview > Log meal** for meals and the [local API](../api/API_CONTRACTS.md) for other manual entries.

## Log a meal

1. Sign in to Personal and select **Log meal**. Check the meal type and time in your profile time zone.
2. Select or drop up to six JPEG or PNG files (10 MB each), or use **Take photo** repeatedly on a supported device. **Analyze** submits pending photos individually. The API strips metadata and shares each visible image with the displayed [vision provider](../integrations/MEAL_PREVIEW.md). Retry failed photos separately. Add photos during review or skip photos and search directly. Unsaved drafts live only in the open dialog.
3. Choose between uncertain suggestions or type a correction. **Search USDA** shares the food name. Pick a match and enter grams. **Preview portion** sends the selected ID to USDA through the API. Changing grams after preview recalculates locally. If no result fits, **Estimate with AI** sends only the reviewed description to the displayed provider. Check the per-100-g values, preparation assumptions and portion weight before choosing **Accept AI estimate**. You can discard it or select a USDA match instead. Recent meals label the source for each food.
4. Check photo numbers for overlapping dishes. The app flags similar names across photos after ignoring punctuation and case. Use **Skip duplicate** for another view of the same portion or **Keep separate** for a different portion. Different names can bypass this check. For refills, add a full or half serving to a reviewed food without another lookup. Editing grams resets the serving size. Removing a photo also removes its food rows after confirmation. Add missing foods or remove unwanted suggestions. A dash indicates an unknown nutrient. **Confirm & save meal** stores the reviewed foods and any original estimation through the [meal API](../api/MEALS.md). The photo is never stored by Trajectory.
5. Expand **Recent meals** to see the five latest meals by consumption time. Saving refreshes the dashboard. Check the selected date range for backdated meals. The charts sum confirmed portions by local day, with whole-day values taking priority per nutrient. An unknown portion value prevents a meal sum for that nutrient. Coverage counts observed days even when some meals went unlogged.

## Explore

- **Overview** shows weight, energy, macronutrients, activity and sleep. The date presets end on the last day in the selected history. Select Custom to include specific calendar dates. The API clips the range to available history. The dashboard shows that actual span if it differs.
- **Daily log** lists dates newest first. Scroll horizontally on smaller screens. A dash means unavailable. A zero is a recorded value.
- **Coverage** shows a calendar strip per metric, from oldest to newest. Expand a row for missing dates. The latest observation and longest gap refer only to the selected range within recorded history.
- **Refresh** reloads the profile and history and resets to the latest 30 days. Changing databases also resets the dates. Theme and navigation are session UI state. The app stores no readings in browser storage.

The energy chart opens in **Daily** with intake on the left and expenditure on the right. Choose **7-day average** for trailing intake and expenditure lines, or **Balance** for signed daily differences and their paired seven-day mean. Each inspection shows the actual observation counts for the selected window. Use **7-day trend** on Sleep or Physical activity to replace the selected-range reference line with a rolling mean. The card headline still summarizes the whole selected range. Choose a pair or use the previous and next buttons for exact daily values. Narrow screens can scroll the chart. Logged intake includes partial days. Balance averages intake minus expenditure only for days before today in the profile time zone with complete intake and recorded expenditure. A whole-day calorie entry counts as complete. For meal logs, select **Review day** and **Mark day complete** once everything has been logged. Reopening the day or changing its meals removes eligibility until reconfirmed. With no eligible days, Balance shows a dash. The daily log, weekly summaries, seven-day balance and coverage use this same rule. The macro scale compares grams without setting targets. The weight panel uses server-computed trailing averages, including observations before the selected window. A hollow marker and dashed segment carry the last available window's mean to the following calendar date when the final day has a mean. It is a visual reference only, excluded from readings, summary statistics and coverage. Fewer than four measured days in the range suppress the chart.

## Trajectory

In Demo select **Trajectory** and choose Ridge or OLS. The history end sets the forecast origin to the following day. Switch between kg, change and percentage. See [interpretation and limitations](../analytics/REGRESSION.md). Signed-in Personal mode uses completed local days and shows training shortfalls for each horizon. Personal error bands are disabled. Hiding weight suppresses this view.

## Forecast readiness

The Coverage page checks the current selection for measured weight and other inputs. These are provisional sample-size rules for exploring models. Meeting a minimum gives no evidence of accuracy. No model is trained or evaluated on this page.

| Weight model | Minimum within the displayed calendar |
| --- | --- |
| Naive forecast | At least one measured weight in the final seven days of the selected range |
| Seven-day moving average | Measured weight on each of the last seven days in the selection |
| Exponential smoothing | 14 measured weight days with at least one in the final seven days |
| Regression data screen | 60 days with measured weight, intake, expenditure, steps and sleep together as a rough coverage check. Actual fitting requires 60 eligible training pairs per horizon |

The seven-day check is stricter than the descriptive rolling average on Overview, which can use incomplete windows. Same-day counts show how many dates have weight and both energy values, then how many also have steps and sleep. Each date counts once. Intake requires a daily calorie total or a reviewed meal day. In Personal, use Overview > Meals > Review day to mark the day complete or reopen it. [Optional estimates](../analytics/IMPUTATION.md) appear as a separate candidate count. Widen a short selection to check longer histories. Hiding weight removes weight coverage, overlap counts and forecast checks from this view.

## Data path

The React client uses TanStack Query and the existing [analytics API](../analytics/ANALYTICS.md). Profile and weekly summaries supply the weight visibility preference and the first and last available dates. Daily, body-trends and quality use the selected range. No weekly average is used to approximate a custom range.

Dataset and date range are part of the query keys. Switching databases unmounts the previous dashboard and cancels pending fetches. When hide_weight is true the client skips body-trends and hides weight in all views. This is a display preference. Daily and weekly payloads still contain weight fields. The application is for a trusted single-user machine.

Compose builds the UI with Node and serves static files through nginx on loopback. The web proxy permits Google account requests, meal previews, meal creation and listing, and read access to profile and the four analytics routes. The API remains separately available on port 8000. In Personal, select **Sync Fitbit** after granting Google Health access. The dashboard refreshes its queries and reports changes. The import is on demand. Record editing, CSV upload and forecasts still have no UI. The standalone [design preview](../../design-system/trajectory/preview.html) still uses a separate fictional fixture.

## Development

Use a recent Docker Compose v2 with additional build context support (2.17 or newer). The UI image runs Vitest, TypeScript and Vite during its build. No host Node installation is needed for Compose. To develop with hot reload, keep the API running on port 8000, stop the dashboard container and run the following from the repository root with Node 22.18 or newer.

```powershell
docker compose stop dashboard
Set-Location apps/frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
npm.cmd run dev
```

On macOS or Linux use cd and npm. End the development server before restarting the dashboard container. To verify the UI, check a short and a long date range, a custom range outside history, the three tabs, an empty profile, hidden weight, error recovery, and both themes. Use fictional data for tests.
