# Body measurements and CSV imports · v0.0.2

Use [Swagger UI](http://127.0.0.1:8000/docs) on the local machine. Every write requires an explicit `dataset=demo` or `dataset=personal`. Reads default to demo. Examples use fictional data. Only use the demo store for experiments. Personal requires [Google sign-in](../integrations/GOOGLE_LOGIN.md). Permanent erasure remains planned.

## Record, correct and remove a measurement

All paths below are relative to `/api/v1`.

| Operation | Route | Result |
| --- | --- | --- |
| GET | `/body-measurements?limit=50&offset=0` | Current records, newest first. Maximum 200 per page. |
| POST | `/body-measurements?dataset=demo` | 201 with a stable ID and revision 1 for a new entry |
| GET | `/body-measurements/{id}` | Current revision or 404 |
| PUT | `/body-measurements/{id}?dataset=demo&expected_revision=1` | Full replacement with incremented revision |
| DELETE | `/body-measurements/{id}?dataset=demo&expected_revision=2` | 204. The event disappears from reads. History remains. |

Send JSON for POST and PUT. A valid example follows.

```json
{
  "measured_at": "2025-02-01T08:00:00-08:00",
  "zone": "America/Vancouver",
  "weight_kg": 78.2,
  "waist_cm": 87,
  "body_fat_pct": 24,
  "methods": {
    "weight_kg": "measured",
    "waist_cm": "measured",
    "body_fat_pct": "estimated"
  }
}
```

- Supply at least one metric. Weight, lean mass and skeletal muscle mass use kg with up to three decimal places. Waist uses cm and body fat uses percentage points from 0 to 100, both with up to two decimals. Use `lean_mass_kg` and `skeletal_muscle_kg` for the other two fields. No implicit imperial conversion.
- Each supplied value has a method of measured, estimated or unknown. Omitted methods default to unknown. Omitted metrics are null, including on PUT. Send only editable fields.
- Use ISO timestamps and an IANA zone. An explicit offset determines the instant. Without an offset the wall time must exist and be unambiguous in the zone. Responses use UTC and preserve the zone. Decimal results are JSON strings.
- BMI uses current profile height. It is null when weight or height is unavailable or when hide_weight is enabled. The raw measurement API still returns weight for editing. Display preferences do not protect access.
- To retry POST safely, generate one UUID per submission and reuse it in the `Idempotency-Key` header. Identical retries return the current revision, or 404 after deletion. Changing the original request under the same key returns 409. Omitting the key creates a new event on each call.
- Use the last seen revision for PUT and DELETE. A stale revision returns 409. Reload before deciding whether to retry. A correction retains the original logical source and event key.

## Import a CSV

Send a UTF-8 file as the raw body with content type `text/csv`. The limit is 1 MiB and 1,000 data rows per request. This PowerShell example writes two fictional observations to the demo database.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$csv = @'
event_id,measured_at,zone,weight_kg,weight_kg_method,waist_cm
a1,2025-02-01T08:00:00,America/Vancouver,78.2,measured,87
a2,2025-02-02T08:00:00,America/Vancouver,78.3,measured,
'@
$report = Invoke-RestMethod -Method Post -Uri "$base/import/csv?dataset=demo&source=sample" -ContentType 'text/csv' -Body $csv
$report
Invoke-RestMethod "$base/ingestion-runs/$($report.run_id)?dataset=demo"
```

For a local file, use `-InFile` with the file path in place of `-Body $csv`. Store personal exports outside the repository. Do not send multipart form data.

Use unique, case-sensitive headers. Include measured_at and at least one metric column. Optional fields include zone (defaults to the profile zone), event_id (up to 128 characters) and a column named after each metric plus `_method`. Blank cells represent missing values.

Keep the same source label across imports from one stream. The default is body. Use 1–64 letters, digits, hyphens or underscores. An explicit event_id identifies one observation in that stream. Otherwise its UTC timestamp identifies it. Distinct sources and manual submissions are independent.

### Reading the report

HTTP 200 means the import was processed. Check status, accepted, duplicates, rejected and issues. The measurement_ids list identifies accepted records, sorted by UUID. Each issue uses a one-based data row number, excluding the header. No rejected values are copied into issue records.

| Code | Meaning |
| --- | --- |
| duplicate | Existing normalized observation. Skipped without error. |
| conflict | Same event key, different content. Review and correct explicitly. |
| deleted | An earlier deletion prevents automatic restoration. |
| invalid_measurement | Check units, time, precision, methods and required values. |
| invalid_text or column_count | Invalid identifier, null byte or unmatched row width. |

The same bytes, source and profile zone replay the original run report. A reordered file triggers row-level checks. A mixed run returns partial. If all rows are rejected the status is failed. No rejected rows means complete. Invalid headers, encoding or malformed CSV fail the file with 422. Unsupported media types return 415 and oversized requests return 413. Unexpected database failures roll back the transaction including its run record.
