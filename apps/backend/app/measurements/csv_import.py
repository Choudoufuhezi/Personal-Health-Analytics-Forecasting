"""Bounded UTF-8 body imports with per-row diagnostics and deterministic retries."""

import csv
import hashlib
from io import StringIO
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.measurements.models import ImportReport, Measurement, RowIssue
from app.measurements.store import MeasurementStore
from app.schema_v1 import issues, metrics, records, runs

MAX_ROWS = 1000
HEADERS = {"event_id", "measured_at", "zone", *metrics, *(f"{name}_method" for name in metrics)}


def parse_csv(content: bytes) -> list[dict[str, str]]:
    try:
        reader = csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        headers = reader.fieldnames or []
        if (
            "measured_at" not in headers
            or not set(metrics).intersection(headers)
            or set(headers) - HEADERS
            or len(set(headers)) != len(headers)
        ):
            raise HTTPException(
                422, "Expected unique supported columns with measured_at and at least one metric"
            )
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
    values = {key: value.strip() for key, value in row.items() if value and value.strip()}
    return Measurement.model_validate(
        {
            "measured_at": values.get("measured_at"),
            "zone": values.get("zone", default_zone),
            **{field: values[field] for field in metrics if field in values},
            "methods": {
                field: values[f"{field}_method"] for field in metrics if f"{field}_method" in values
            },
        }
    )


def import_row(
    store: MeasurementStore, source_id: UUID, run_id: UUID, number: int, row: dict[str, str]
) -> RowIssue | None:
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

    key = f"id:{external_id}" if external_id else f"time:{data.measured_at.isoformat()}"
    latest = store.conn.execute(
        select(records.c.operation, records.c.payload)
        .where(
            records.c.user_id == store.owner,
            records.c.source_id == source_id,
            records.c.kind == "body",
            records.c.event_key == key,
        )
        .order_by(records.c.revision.desc())
        .limit(1)
    ).first()
    if latest:
        code = "conflict"
        if latest.operation == "delete":
            code = "deleted"
        elif Measurement.model_validate(latest.payload) == data:
            code = "duplicate"
        return RowIssue(row_number=number, code=code)
    store.append(source_id, run_id, key, 1, data, data.zone)
    return None


def report(store: MeasurementStore, run_id: UUID) -> ImportReport:
    status = store.conn.scalar(
        select(runs.c.status).where(
            runs.c.id == run_id, runs.c.user_id == store.owner, runs.c.request_key.like("csv:%")
        )
    )
    if not status:
        raise HTTPException(404, "CSV run not found")
    measurement_ids = store.conn.scalars(
        select(records.c.id)
        .where(records.c.user_id == store.owner, records.c.run_id == run_id)
        .order_by(records.c.id)
    ).all()
    query = (
        select(issues.c.row_number, issues.c.code, issues.c.field_name)
        .where(issues.c.run_id == run_id, issues.c.user_id == store.owner)
        .order_by(issues.c.row_number)
    )
    errors = [RowIssue.model_validate(row) for row in store.conn.execute(query).mappings()]
    duplicates = sum(issue.code == "duplicate" for issue in errors)
    return ImportReport(
        dataset=store.dataset,
        run_id=run_id,
        status=status,
        accepted=len(measurement_ids),
        measurement_ids=list(measurement_ids),
        duplicates=duplicates,
        rejected=len(errors) - duplicates,
        issues=errors,
    )


def import_csv(store: MeasurementStore, content: bytes, source: str) -> ImportReport:
    rows = parse_csv(content)
    source_id = store.source(f"csv:{source}", "csv")
    key = f"csv:{store.profile.timezone}:{hashlib.sha256(content).hexdigest()}"
    existing = store.find_run(source_id, key)
    if existing:
        return report(store, existing)

    run_id = store.start_run(source_id, key)
    rejected = 0
    for number, row in enumerate(rows, 1):
        issue = import_row(store, source_id, run_id, number, row)
        if issue:
            duplicate = issue.code == "duplicate"
            if not duplicate:
                rejected += 1
            store.conn.execute(
                issues.insert().values(
                    user_id=store.owner,
                    run_id=run_id,
                    severity="info" if duplicate else "error",
                    **issue.model_dump(),
                )
            )
    status = "complete"
    if rejected:
        status = "failed" if rejected == len(rows) else "partial"
    store.finish_run(run_id, status)
    return report(store, run_id)
