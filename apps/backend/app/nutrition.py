"""One revision stream per owner and local day. Values represent full-day totals."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Self
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.db import Dataset
from app.measurements.routes import session
from app.measurements.store import MeasurementStore
from app.schema_v1 import records, sources
from app.schema_v2 import nutrition

router = APIRouter(prefix="/api/v1/nutrition", tags=["Daily nutrition"])
Amount = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class DailyTotals(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)

    zone: str = Field(min_length=1, max_length=100)
    energy_intake_kcal: Amount | None = None
    protein_g: Amount | None = None
    carbohydrate_g: Amount | None = None
    fat_g: Amount | None = None
    reported_expenditure_kcal: Amount | None = Field(
        default=None, description="Fallback total daily expenditure, including resting energy."
    )

    @model_validator(mode="after")
    def validate_totals(self) -> Self:
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as error:
            raise ValueError("Invalid time zone") from error
        if not self.model_dump(include=set(DailyTotals.model_fields) - {"zone"}, exclude_none=True):
            raise ValueError("Supply at least one daily total")
        return self


class SavedTotals(DailyTotals):
    local_date: date
    dataset: Dataset
    revision: int
    record_id: UUID
    source: str


def latest(store: MeasurementStore, day: date):
    query = (
        select(records, sources.c.source_key)
        .join(sources, sources.c.id == records.c.source_id)
        .where(
            records.c.user_id == store.owner,
            records.c.kind == "nutrition",
            records.c.event_key == day.isoformat(),
        )
        .order_by(records.c.revision.desc())
        .limit(1)
    )
    return store.conn.execute(query).mappings().first()


def read_totals(store: MeasurementStore, day: date) -> SavedTotals:
    row = latest(store, day)
    if not row or row.operation == "delete":
        revision = row.revision if row else 0
        raise HTTPException(404, "No daily totals", headers={"X-Revision": str(revision)})
    columns = [column for column in nutrition.c if column.name != "user_id"]
    values = (
        store.conn.execute(
            select(*columns).where(
                nutrition.c.user_id == store.owner, nutrition.c.record_id == row.id
            )
        )
        .mappings()
        .one()
    )
    return SavedTotals(
        **values,
        zone=row.zone,
        dataset=store.dataset,
        revision=row.revision,
        source=row.source_key,
    )


def append_day(
    store: MeasurementStore, day: date, expected_revision: int, totals: DailyTotals | None
) -> None:
    current = latest(store, day)
    if expected_revision != (current.revision if current else 0):
        raise HTTPException(409, "Stale revision. Reload the day before editing.")
    if totals is None and (current is None or current.operation == "delete"):
        raise HTTPException(404, "No daily totals")

    revision = expected_revision + 1
    source_id = current.source_id if current else store.source("manual", "manual")
    run_id = store.start_run(source_id, f"nutrition:{day}:{revision}")
    record_id = uuid4()
    store.conn.execute(
        records.insert().values(
            id=record_id,
            user_id=store.owner,
            source_id=source_id,
            run_id=run_id,
            kind="nutrition",
            event_key=day.isoformat(),
            revision=revision,
            zone=totals.zone if totals else current.zone,
            operation="upsert" if totals else "delete",
            payload=totals.model_dump(mode="json") if totals else None,
            quality="accepted",
        )
    )
    if totals:
        store.conn.execute(
            nutrition.insert().values(
                user_id=store.owner,
                record_id=record_id,
                local_date=day,
                **totals.model_dump(exclude={"zone"}),
            )
        )
    store.finish_run(run_id)


@router.get("/{day}")
def get_day(day: date, dataset: Dataset = Dataset.demo) -> SavedTotals:
    """Missing days return 404 with X-Revision for the next write."""
    with session(dataset) as store:
        return read_totals(store, day)


@router.put("/{day}")
def put_day(
    day: date, dataset: Dataset, expected_revision: Annotated[int, Query(ge=0)], data: DailyTotals
) -> SavedTotals:
    """Create with revision zero or replace the entire day using its latest revision."""
    with session(dataset, writing=True) as store:
        append_day(store, day, expected_revision, data)
        return read_totals(store, day)


@router.delete("/{day}", status_code=204)
def delete_day(
    day: date, dataset: Dataset, expected_revision: Annotated[int, Query(ge=1)]
) -> Response:
    """Append a tombstone and return its revision for a possible future restore."""
    with session(dataset, writing=True) as store:
        append_day(store, day, expected_revision, None)
        return Response(status_code=204, headers={"X-Revision": str(expected_revision + 1)})
