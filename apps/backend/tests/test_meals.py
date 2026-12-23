"""Meal snapshots in the rollback-only demo database."""

from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.schema_v1 import records, runs, users


def revision(db, original=None, number=1, delete=False):
    run = db.execute(select(runs)).first()
    rid = uuid4()
    db.execute(
        records.insert().values(
            id=rid,
            user_id=run.user_id,
            source_id=run.source_id,
            run_id=run.id,
            kind="meal",
            event_key=str(original or rid),
            revision=number,
            operation="delete" if delete else "upsert",
            zone="America/Vancouver",
            payload=None if delete else {},
            quality="accepted",
        )
    )
    return {"rid": rid, "owner": run.user_id}


def header(db, params, ai=False, day="2025-01-01", count=1):
    db.execute(
        text("""
        INSERT INTO app.meals (record_id,user_id,consumed_at,local_date,meal_type,item_count,has_ai)
        VALUES (:rid,:owner,'2025-01-02 02:00+00',:day,'dinner',:count,:ai)
    """),
        dict(params, day=day, count=count, ai=ai),
    )


def item(db, params, position=1, grams=150, suggestion=None):
    db.execute(
        text("""
        INSERT INTO app.meal_items
            (record_id,user_id,position,food_name,confirmed_weight_g,
             energy_kcal_100g,protein_g_100g,fat_g_100g,suggestion_index)
        VALUES (:rid,:owner,:position,'Sample soup',:grams,120,8,0,:suggestion)
    """),
        dict(params, position=position, grams=grams, suggestion=suggestion),
    )


def analysis(db, params):
    db.execute(
        text("""
        INSERT INTO raw.ai_estimations
            (record_id,user_id,provider,model,estimated_at,analysis)
        VALUES (:rid,:owner,'example','test-model',now(),
            '{"items": [{"food": "stew", "low_g": 100, "high_g": 140, "alternatives": []}],
              "uncertainties": []}')
    """),
        params,
    )


def check(db):
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    db.execute(text("SET CONSTRAINTS ALL DEFERRED"))


def test_meal_history(db):
    first = revision(db)
    header(db, first, ai=True, count=2)
    analysis(db, first)
    item(db, first, suggestion=0)
    item(db, first, position=2, grams=50)
    check(db)
    second = revision(db, first["rid"], 2)
    header(db, second)
    item(db, second, grams=200)
    check(db)
    revision(db, first["rid"], 3, delete=True)
    check(db)
    rows = db.execute(
        text("""
        SELECT r.revision, i.energy_kcal, i.protein_g, i.fat_g, i.carbohydrate_g
        FROM raw.source_records r
        LEFT JOIN app.meal_items i ON r.id=i.record_id
        WHERE r.kind='meal' AND r.event_key=:key ORDER BY r.revision,i.position
    """),
        {"key": str(first["rid"])},
    ).all()
    assert rows == [
        (1, 180, 12, 0, None),
        (1, 60, 4, 0, None),
        (2, 240, 16, 0, None),
        (3, None, None, None, None),
    ]


@pytest.mark.parametrize(
    "case",
    ["missing", "empty", "gap", "wrong_day", "missing_ai", "bad_index", "late_item", "late_ai"],
)
def test_invalid_snapshot(db, case):
    p = revision(db)
    if case != "missing":
        header(
            db,
            p,
            ai=case in ("missing_ai", "bad_index"),
            day="2025-01-02" if case == "wrong_day" else "2025-01-01",
        )
        if case != "empty":
            item(
                db,
                p,
                position=2 if case == "gap" else 1,
                suggestion=1 if case == "bad_index" else None,
            )
        if case == "bad_index":
            analysis(db, p)
        if case.startswith("late"):
            check(db)
            if case == "late_ai":
                analysis(db, p)
            else:
                item(db, p, position=2)
    with pytest.raises(IntegrityError, match="meal"):
        check(db)


@pytest.mark.parametrize("grams", ["0", "-1", "NaN", "10001"])
def test_invalid_portion(db, grams):
    p = revision(db)
    header(db, p)
    with pytest.raises(IntegrityError):
        item(db, p, grams=grams)


def test_wrong_item_owner(db):
    p = revision(db)
    header(db, p)
    other = db.scalar(users.insert().returning(users.c.id))
    with pytest.raises(IntegrityError):
        item(db, dict(p, owner=other))


@pytest.mark.parametrize("table", ["app.meals", "app.meal_items", "raw.ai_estimations"])
def test_cannot_erase_snapshot(db, table):
    p = revision(db)
    header(db, p, ai=True)
    item(db, p)
    analysis(db, p)
    check(db)
    with pytest.raises(IntegrityError, match="Append a revision"):
        db.execute(text(f"DELETE FROM {table} WHERE record_id=:rid"), p)
