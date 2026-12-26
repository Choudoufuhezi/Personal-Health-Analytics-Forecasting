"""Persist one complete snapshot per revision. Reads never mix rows across revisions."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import bindparam

from app.meals.models import Amounts, Estimation, Meal, SavedItem, SavedMeal
from app.measurements.store import MeasurementStore
from app.schema_v1 import records

# Rank before filtering dates or joining typed rows. Otherwise a move or deletion
# can bring a previous revision back into the list.
HEADERS = text("""
    WITH latest AS (
        SELECT DISTINCT ON (event_key)
            event_key, id, user_id, revision, zone, created_at, operation, quality
        FROM raw.source_records
        WHERE user_id = :owner AND kind = 'meal'
          AND (CAST(:key AS text) IS NULL OR event_key = :key)
        ORDER BY event_key, revision DESC
    )
    SELECT r.event_key AS id, r.id AS record_id, r.revision, r.zone, r.created_at,
           m.consumed_at, m.local_date, m.meal_type, a.provider, a.model,
           a.model_version, a.estimated_at, a.analysis
    FROM latest r
    JOIN app.meals m ON m.user_id = r.user_id AND m.record_id = r.id
    LEFT JOIN raw.ai_estimations a ON a.user_id = r.user_id AND a.record_id = r.id
    WHERE r.operation = 'upsert' AND r.quality = 'accepted'
      AND (CAST(:start AS date) IS NULL OR m.local_date >= :start)
      AND (CAST(:end AS date) IS NULL OR m.local_date <= :end)
    ORDER BY m.consumed_at DESC, r.event_key
    LIMIT :limit OFFSET :offset
""")

ITEMS = text("""
    SELECT * FROM app.meal_items
    WHERE user_id = :owner AND record_id = ANY(:ids)
    ORDER BY record_id, position
""")


def totals(items: list[SavedItem]) -> Amounts:
    result = {}
    for name in Amounts.model_fields:
        values = [getattr(item, name) for item in items]
        result[name] = None if None in values else sum(values, Decimal(0)).quantize(Decimal("0.01"))
    return Amounts(**result)


def read(
    store: MeasurementStore,
    *,
    meal_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: int = 1,
    offset: int = 0,
) -> list[SavedMeal]:
    params = dict(
        owner=store.owner,
        key=str(meal_id) if meal_id else None,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    headers = store.conn.execute(HEADERS, params).mappings().all()
    if not headers:
        return []
    ids = [row.record_id for row in headers]
    grouped: dict[UUID, list[SavedItem]] = defaultdict(list)
    for row in store.conn.execute(ITEMS, dict(owner=store.owner, ids=ids)).mappings():
        grouped[row.record_id].append(SavedItem(**{k: row[k] for k in SavedItem.model_fields}))
    meals = []
    for row in headers:
        items = grouped[row.record_id]
        estimation = None
        if row.provider is not None:
            estimation = Estimation(**{k: row[k] for k in Estimation.model_fields})
        meals.append(
            SavedMeal(
                dataset=store.dataset,
                id=row.id,
                record_id=row.record_id,
                revision=row.revision,
                created_at=row.created_at,
                consumed_at=row.consumed_at,
                zone=row.zone,
                local_date=row.local_date,
                meal_type=row.meal_type,
                estimation=estimation,
                items=items,
                totals=totals(items),
            )
        )
    return meals


def get(store: MeasurementStore, meal_id: UUID) -> SavedMeal:
    matches = read(store, meal_id=meal_id)
    if not matches:
        raise HTTPException(404, "Meal not found")
    return matches[0]


def write_snapshot(store: MeasurementStore, rid: UUID, data: Meal) -> None:
    keys = dict(owner=store.owner, rid=rid)
    store.conn.execute(
        text("""
        INSERT INTO app.meals
            (user_id, record_id, consumed_at, local_date, meal_type, item_count, has_ai)
        VALUES (:owner, :rid, :consumed_at, :day, :meal_type, :count, :has_ai)
    """),
        dict(
            keys,
            consumed_at=data.consumed_at,
            day=data.day,
            meal_type=data.meal_type,
            count=len(data.items),
            has_ai=data.estimation is not None,
        ),
    )
    if data.estimation:
        statement = text("""
            INSERT INTO raw.ai_estimations
                (user_id, record_id, provider, model, model_version, estimated_at, analysis)
            VALUES (:owner, :rid, :provider, :model, :model_version, :estimated_at, :analysis)
        """).bindparams(bindparam("analysis", type_=JSONB))
        store.conn.execute(
            statement,
            dict(
                keys,
                **data.estimation.model_dump(exclude={"analysis"}),
                analysis=data.estimation.analysis.model_dump(mode="json"),
            ),
        )
    store.conn.execute(
        text("""
        INSERT INTO app.meal_items
            (user_id, record_id, position, food_name, confirmed_weight_g,
             ai_nutrition, fdc_id, retrieved_at, suggestion_index, energy_kcal_100g,
             protein_g_100g, carbohydrate_g_100g, fat_g_100g)
        VALUES (:owner, :rid, :position, :food_name, :confirmed_weight_g,
                :ai_nutrition, :fdc_id, :retrieved_at, :suggestion_index, :energy_kcal_100g,
                :protein_g_100g, :carbohydrate_g_100g, :fat_g_100g)
    """).bindparams(bindparam("ai_nutrition", type_=JSONB(none_as_null=True))),
        [
            dict(
                keys,
                position=i,
                ai_nutrition=item.ai_nutrition.model_dump(mode="json")
                if item.ai_nutrition
                else None,
                **item.model_dump(exclude={"ai_nutrition"}),
            )
            for i, item in enumerate(data.items, 1)
        ],
    )


def append(
    store: MeasurementStore,
    source: UUID,
    request_key: str,
    meal_id: UUID,
    revision: int,
    zone: str,
    data: Meal | None,
) -> None:
    if data:
        count = len(data.estimation.analysis.items) if data.estimation else 0
        if any(i.suggestion_index is not None and i.suggestion_index >= count for i in data.items):
            raise HTTPException(422, "Suggestion index outside the meal analysis")
    run = store.start_run(source, request_key)
    rid = meal_id if revision == 1 else uuid4()
    store.conn.execute(
        records.insert().values(
            user_id=store.owner,
            source_id=source,
            run_id=run,
            id=rid,
            kind="meal",
            event_key=str(meal_id),
            revision=revision,
            zone=zone,
            quality="accepted",
            operation="upsert" if data else "delete",
            payload=data.model_dump(mode="json") if data else None,
        )
    )
    if data:
        write_snapshot(store, rid, data)
    store.finish_run(run)


def create(store: MeasurementStore, data: Meal, request_id: UUID) -> SavedMeal:
    source = store.source("manual:meal", "manual")
    key = f"create:{request_id}"
    previous = store.find_run(source, key)
    if previous:
        original = store.conn.execute(
            select(records.c.id, records.c.payload).where(
                records.c.user_id == store.owner,
                records.c.run_id == previous,
                records.c.kind == "meal",
            )
        ).one()
        if Meal.model_validate(original.payload) != data:
            raise HTTPException(409, "Idempotency key already used with different data")
        return get(store, original.id)
    meal_id = uuid4()
    append(store, source, key, meal_id, 1, data.zone, data)
    return get(store, meal_id)


def revise(store: MeasurementStore, meal_id: UUID, expected: int, data: Meal | None) -> None:
    current = get(store, meal_id)
    if current.revision != expected:
        raise HTTPException(409, "Stale revision. Reload the meal before editing.")
    if data and current.estimation:
        if data.estimation and data.estimation != current.estimation:
            raise HTTPException(409, "Cannot replace the original analysis")
        data = data.model_copy(update={"estimation": current.estimation})
    source = store.conn.execute(
        select(records.c.source_id).where(
            records.c.id == current.record_id, records.c.user_id == store.owner
        )
    ).scalar_one()
    append(
        store,
        source,
        f"revision:{meal_id}:{expected + 1}",
        meal_id,
        expected + 1,
        data.zone if data else current.zone,
        data,
    )
