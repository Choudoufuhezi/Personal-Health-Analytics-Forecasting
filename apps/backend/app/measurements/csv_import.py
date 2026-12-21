"""Bounded UTF-8 body imports with per-row diagnostics and deterministic retries."""

import csv
import hashlib
from io import StringIO
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from app.measurements.import_reports import read_import_report, record_issue
from app.measurements.models import ImportReport, Measurement, RowIssue
from app.measurements.store import MeasurementStore
from app.schema_v1 import metrics

MAX_ROWS = 1000
METRIC_COLUMNS = set(metrics)
METHOD_COLUMNS = {f"{name}_method" for name in metrics}
ALLOWED_COLUMNS = {"event_id", "measured_at", "zone"} | METRIC_COLUMNS | METHOD_COLUMNS


def validate_headers(headers: list[str]) -> None:
    """Reject unknown or repeated names before DictReader can overwrite values."""
    columns = set(headers)
    has_time = "measured_at" in columns
    has_measurements = bool(columns & METRIC_COLUMNS)
    has_duplicates = len(columns) != len(headers)
    unknown_columns = columns - ALLOWED_COLUMNS

    if not has_time or not has_measurements or has_duplicates or unknown_columns:
        raise HTTPException(
            422, "Expected unique supported columns with measured_at and at least one metric"
        )


def parse_csv(content: bytes) -> list[dict[str, str]]:
    """Reject malformed files as a whole. Validate individual values during import."""
    try:
        # Excel exports may start with a UTF-8 byte order mark.
        stream = StringIO(content.decode("utf-8-sig"), newline="")
        reader = csv.DictReader(stream, strict=True)
        validate_headers(list(reader.fieldnames or []))

        rows: list[dict[str, str]] = []
        for row in reader:
            if len(rows) >= MAX_ROWS:
                raise HTTPException(413, "Maximum 1000 CSV data rows")
            rows.append(row)
    except (UnicodeDecodeError, csv.Error) as error:
        raise HTTPException(422, "Expected well-formed UTF-8 CSV") from error
    if not rows:
        raise HTTPException(422, "No CSV data rows")
    return rows


def parse_measurement(row: dict[str, str], default_zone: str) -> Measurement:
    """Map flat CSV columns to the same model used for manual measurements."""
    values = {key: value.strip() for key, value in row.items() if value and value.strip()}
    measurements = {}
    methods = {}
    for metric in metrics:
        if metric in values:
            measurements[metric] = values[metric]
        method_column = f"{metric}_method"
        if method_column in values:
            methods[metric] = values[method_column]

    return Measurement.model_validate(
        {
            "measured_at": values.get("measured_at"),
            "zone": values.get("zone", default_zone),
            "methods": methods,
            **measurements,
        }
    )


def import_row(
    store: MeasurementStore, source_id: UUID, run_id: UUID, number: int, row: dict[str, str]
) -> RowIssue | None:
    """Append one new observation or return a diagnostic for this data row."""
    # DictReader assigns extra cells to a None key and missing cells a None value.
    if None in row or None in row.values():
        return RowIssue(row_number=number, code="column_count")
    external_id = row.get("event_id", "").strip()
    if len(external_id) > 128 or any("\x00" in value for value in row.values()):
        return RowIssue(row_number=number, code="invalid_text")
    try:
        data = parse_measurement(row, store.profile.timezone)
    except ValidationError as error:
        location = error.errors(include_input=False)[0]["loc"]
        field = str(location[0]) if location else None
        return RowIssue(row_number=number, code="invalid_measurement", field_name=field)

    if external_id:
        event_key = f"id:{external_id}"
    else:
        event_key = f"time:{data.measured_at.isoformat()}"

    latest = store.latest_revision(source_id, event_key)
    if latest is None:
        store.append(source_id, run_id, event_key, 1, data, data.zone)
        return None

    if latest.operation == "delete":
        return RowIssue(row_number=number, code="deleted")

    previous = Measurement.model_validate(latest.payload)
    code = "duplicate" if previous == data else "conflict"
    return RowIssue(row_number=number, code=code)


def import_status(rejected: int, total: int) -> str:
    """Duplicates are successful no-ops, including a file of only duplicates."""
    if rejected == 0:
        return "complete"
    if rejected == total:
        return "failed"
    return "partial"


def import_csv(store: MeasurementStore, content: bytes, source: str) -> ImportReport:
    """Replay matching submissions or process a new file in the caller's transaction."""
    rows = parse_csv(content)
    source_id = store.source(f"csv:{source}", "csv")

    # The same local timestamps can mean different instants after a profile change.
    digest = hashlib.sha256(content).hexdigest()
    request_key = f"csv:{store.profile.timezone}:{digest}"
    previous_run = store.find_run(source_id, request_key)
    if previous_run:
        return read_import_report(store, previous_run)

    run_id = store.start_run(source_id, request_key)
    rejected = 0
    for number, row in enumerate(rows, start=1):
        issue = import_row(store, source_id, run_id, number, row)
        if issue is None:
            continue
        record_issue(store, run_id, issue)
        if issue.code != "duplicate":
            rejected += 1

    store.finish_run(run_id, import_status(rejected, len(rows)))
    return read_import_report(store, run_id)
