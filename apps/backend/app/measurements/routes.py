"""Local body measurement and import endpoints."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.db import Dataset, engine
from app.measurements.csv_import import import_csv
from app.measurements.import_reports import read_import_report
from app.measurements.models import ImportReport, Measurement, SavedMeasurement
from app.measurements.store import MeasurementStore

router = APIRouter(prefix="/api/v1", tags=["Body measurements"])
PATH = "/body-measurements"
REVISION_PATH = PATH + "/{measurement_id}"
Revision = Annotated[int, Query(ge=1)]
MAX_BYTES = 1024 * 1024


@contextmanager
def session(dataset: Dataset, *, writing: bool = False) -> Iterator[MeasurementStore]:
    with engine(dataset).begin() as conn:
        yield MeasurementStore(conn, dataset, writing=writing)


@router.get(PATH)
def list_measurements(
    dataset: Dataset = Dataset.demo,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SavedMeasurement]:
    with session(dataset) as store:
        return store.list_current(limit, offset)


@router.get(REVISION_PATH)
def read_measurement(measurement_id: UUID, dataset: Dataset = Dataset.demo) -> SavedMeasurement:
    with session(dataset) as store:
        return store.response(store.get(measurement_id))


@router.post(PATH, status_code=201)
def create_measurement(
    data: Measurement, dataset: Dataset, idempotency_key: Annotated[UUID | None, Header()] = None
) -> SavedMeasurement:
    """Supply an Idempotency-Key UUID to safely replay a submission."""
    with session(dataset, writing=True) as store:
        return store.create(data, idempotency_key or uuid4())


@router.put(REVISION_PATH)
def replace_measurement(
    measurement_id: UUID, expected_revision: Revision, data: Measurement, dataset: Dataset
) -> SavedMeasurement:
    """Replace the current observation. Omitted metrics become null."""
    with session(dataset, writing=True) as store:
        store.revise(measurement_id, expected_revision, data)
        return store.response(store.get(measurement_id))


@router.delete(REVISION_PATH, status_code=204)
def delete_measurement(
    measurement_id: UUID, expected_revision: Revision, dataset: Dataset
) -> Response:
    """Hide the observation by appending a deletion revision. History is retained."""
    with session(dataset, writing=True) as store:
        store.revise(measurement_id, expected_revision, None)
    return Response(status_code=204)


def run_import(dataset: Dataset, content: bytes, source: str) -> ImportReport:
    with session(dataset, writing=True) as store:
        return import_csv(store, content, source)


@router.post(
    "/import/csv",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "text/csv": {
                    "schema": {"type": "string"},
                    "example": "measured_at,zone,weight_kg\n2025-02-01T08:00:00,America/Vancouver,78.2",
                }
            },
        }
    },
)
async def upload_csv(
    request: Request,
    dataset: Dataset,
    source: Annotated[str, Query(pattern=r"^[a-zA-Z0-9_-]{1,64}$")] = "body",
) -> ImportReport:
    """Send raw UTF-8 text/csv, up to 1 MiB and 1,000 data rows."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "text/csv":
        raise HTTPException(415, "Expected text/csv")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Maximum CSV size is 1 MiB")
        content.extend(chunk)
    return await run_in_threadpool(run_import, dataset, bytes(content), source)


@router.get("/ingestion-runs/{run_id}")
def read_import(run_id: UUID, dataset: Dataset = Dataset.demo) -> ImportReport:
    with session(dataset) as store:
        return read_import_report(store, run_id)
