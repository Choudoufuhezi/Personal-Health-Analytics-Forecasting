# Trajectory design system

Open [preview.html](preview.html) locally to inspect the components. Import [tokens.css](tokens.css) for the shared values. The preview works offline with fictional data. It reads no user files or APIs.

## Start with the trend

Give the user one question to answer first. How has my average changed over the selected dates? Put the metric, unit, coverage and comparison dates together. Keep the chart and daily records within the same reading flow. Use the precision of a portfolio chart and the quiet pace of a personal journal.

UI UX Pro Max suggested a dense analytics workspace. Trajectory keeps its range control, aligned columns and compact log. A single trend takes priority over a bank of indicators. Leave room around the primary number and keep actions away from observations.

## Foundations

The CSS variables define both palettes. Set data-theme="dark" on the document root for dark mode. Start with the device preference and allow a manual override. Do not load fonts or analytics from third parties.

| Role | Use |
| --- | --- |
| canvas / surface / rule | Cool neutral page, opaque panels and decorative 1 px separators |
| ink / secondary | Titles, readings / captions, units and metadata |
| action / on-action | Selected range and primary buttons. One primary action per task |
| trend / tint | Solid rolling line and quiet information badges |
| point | Raw observations, circles only. Use ink for their text |
| estimate | Future projection, dashed line with labelled band |
| error | Failed operations with recovery text. Weight changes stay neutral |
| focus | 3 px keyboard outline with 2 px offset |

Use Fira Sans with Segoe UI and Arial fallbacks. Keep tabular numerals for comparisons. Reserve Fira Code or Consolas for timestamps, identifiers and token values. Use sentence case.

| Role | Size / line height | Weight |
| --- | --- | --- |
| Primary value | 48 px / 1.1 | 700 |
| Page heading | 32 px / 1.2, 26 px on phones | 700 |
| Panel heading | 20 px / 1.2 | 700 |
| Body | 16 px / 1.5 | 400 |
| Tables and supporting text | 14 px / 1.5 | 400–600 |
| Axis labels | 12 px minimum | 400 |

Use rem for text. Space with 4, 8, 12, 16, 24 and 32 px steps. Center content at 1160 px maximum, with 4% side gutters. Above 960 px use a 2 to 1 chart and log split with a 24 px gap. Stack the log below the chart on narrower screens. Let controls wrap. At phone widths reduce axis labels to the start, midpoint and end. Preserve units and dates.

## Components

- **Metric** — Keep one decimal for kg, show the unit once and calculate changes before rounding. Include the date of the latest reading when it differs from the range end.
- **Range selector** — Use a labelled group of single-select pressed buttons. Default to 30D. Offer 7D and 14D. Update chart, comparison and log together, retain keyboard focus and announce the summary politely.
- **Panels** — Use a 20 px radius, thin rule and 16–28 px padding. Give controls a 10 px radius. Use simple line SVG icons alongside text. Avoid decorative shadows and animated counters.
- **Log** — Newest date first. Left-align date headers and right-align numeric columns. Include units in the caption or heading. Make a scrolling region keyboard accessible. Use a dash with an explicit missing-data key.
- **Feedback** — Reserve chart space while loading and announce progress. For an empty range offer a wider period. For a failed request preserve the chosen range and offer Retry. Label demo data visibly and never fill personal gaps with demo values.

## Reading the chart

Use [mart_body_trends](../../analytics/dbt/models/marts/mart_body_trends.sql) as the data contract. Plot weight_kg as isolated circles. Plot weight_ma_7d as a 3 px solid line. Use calendar dates on the horizontal axis and label kg on the vertical scale. Show gaps where an average is null. Keep raw measurements absent on missing days even when the average exists. With fewer than four readings prefer a summary and log.

The headline reports the final seven-day mean with weight_observations_7d out of seven. The comparison subtracts the first displayed mean from the last. Label its start date. This differs from weight_change_7d, which compares two individual measurements exactly seven days apart. Hide the comparison if an endpoint is missing. Query computed averages before trimming dates to the viewport. The preview includes six prior days for this reason.

Use a consistent axis across comparable windows, expanding to include all values in production. The preview fixes the axis for its fixture. The faint wash below the historical line carries no statistical meaning. For future forecasts remove the wash, mark the observation cutoff, label the dashed projection, and state the interval level and horizon. Never imply certainty or assign success and failure colours to body changes.

## Energy and nutrition

Use the same visible calendar range for all panels. On wide screens pair the weight trend with daily energy averages, then pair the energy comparison with macronutrients. Keep the full-width daily log beneath both rows. Stack in reading order on narrow screens. Keep the date column visible when scrolling through the log.

- **Daily averages** - Show intake, expenditure and signed balance in kcal per day. Each average uses its own observed dates. Display coverage beside each value. For balance, average daily differences over paired dates only. Preserve zero and show a dash for missing data. Keep signs neutral.
- **Comparison** - Pair intake on the left and expenditure on the right with a shared zero baseline. Use the intake and expenditure colour tokens. Omit missing bars. Allow direct day selection and previous/next buttons. Always show exact values as text.
- **Macronutrients** - Compare average protein, carbohydrate and fat in grams with a common linear scale. Use independent coverage counts. Bar length represents grams, never a target percentage. Use the protein, carbs and fat tokens.
- **Data** - The offline fixture uses 0 to 3,000 kcal and 0 to 300 g. Expand scales for larger values in production. Use [daily analytics](../../docs/analytics/ANALYTICS.md) for arbitrary ranges. Weekly results include whole intersecting weeks.

## Review before release

Check normal text at 4.5 to 1 and informative marks at 3 to 1 in both themes. Keep hit targets at least 44 by 44 px with 8 px gaps. Confirm keyboard access, meaningful names, visible focus, 200% zoom and no horizontal page overflow at 320 px. Provide exact chart values in a table. Use 160 ms colour transitions and disable them for reduced motion. Verify missing, partial, stale, empty and failed states separately.
