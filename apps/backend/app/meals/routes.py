"""Confirmed meal snapshots. No external requests or daily-total writes."""

from datetime import date
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Query, Response

from app.db import Dataset
from app.meals import store
from app.meals.models import Meal, SavedMeal
from app.measurements.routes import Revision, session

router = APIRouter(prefix="/api/v1/meals", tags=["Meals"])


@router.get("")
def list_meals(
    dataset: Dataset = Dataset.demo,
    start: date | None = None,
    end: date | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SavedMeal]:
    """Use inclusive local calendar dates."""
    if start and end and end < start:
        raise HTTPException(422, "End precedes start")
    with session(dataset) as db:
        return store.read(db, start=start, end=end, limit=limit, offset=offset)


@router.get("/{meal_id}")
def read_meal(meal_id: UUID, dataset: Dataset = Dataset.demo) -> SavedMeal:
    with session(dataset) as db:
        return store.get(db, meal_id)


@router.post("", status_code=201)
def create_meal(
    data: Meal, dataset: Dataset, idempotency_key: Annotated[UUID | None, Header()] = None
) -> SavedMeal:
    """Use an Idempotency-Key UUID to retry a confirmed submission."""
    with session(dataset, writing=True) as db:
        return store.create(db, data, idempotency_key or uuid4())


@router.put("/{meal_id}")
def replace_meal(
    meal_id: UUID, expected_revision: Revision, data: Meal, dataset: Dataset
) -> SavedMeal:
    """Replace the full item list while preserving the original model analysis."""
    with session(dataset, writing=True) as db:
        store.revise(db, meal_id, expected_revision, data)
        return store.get(db, meal_id)


@router.delete("/{meal_id}", status_code=204)
def delete_meal(meal_id: UUID, expected_revision: Revision, dataset: Dataset) -> Response:
    """Append a deletion revision and retain the meal history."""
    with session(dataset, writing=True) as db:
        store.revise(db, meal_id, expected_revision, None)
    return Response(status_code=204)
