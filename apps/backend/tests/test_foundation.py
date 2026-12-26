from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db import Dataset, check_identity, engine
from app.schema_v1 import (
    activity,
    body,
    forecast_runs,
    metadata,
    points,
    profiles,
    records,
    runs,
    schemas,
    sleep,
    sources,
    users,
)
from app.seed import seed_demo


def test_migration(db):
    assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0007"
    for name in ("app.meals", "app.meal_items", "raw.ai_estimations"):
        assert db.scalar(text("SELECT to_regclass(:name)"), {"name": name})
    assert db.scalar(text("SELECT to_regclass('app.google_sync_state')"))
    assert db.scalar(text("SELECT to_regclass('app.nutrition_daily')"))
    assert set(schemas) <= set(
        db.scalars(text("SELECT schema_name FROM information_schema.schemata"))
    )
    assert len(metadata.tables) == 13
    for name in metadata.tables:
        assert db.scalar(text("SELECT to_regclass(:name)"), dict(name=name))


def test_demo_role_cannot_connect_to_personal():
    url = engine(Dataset.demo).url
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        psycopg.connect(
            host=url.host,
            user=url.username,
            password=url.password,
            dbname="trajectory_personal",
            connect_timeout=3,
        )


def test_seed_is_repeatable_and_guarded(db):
    owner = db.scalar(select(profiles.c.user_id))
    original = db.scalar(select(func.count()).select_from(records))
    seed_demo(db, owner)
    assert original == db.scalar(select(func.count()).select_from(records))
    # User edits and CSV imports can coexist with the original synthetic rows.
    for table, expected in ((activity, 360), (body, 312), (sleep, 340)):
        count = (
            select(func.count())
            .select_from(table)
            .join(records, table.c.record_id == records.c.id)
            .join(sources, sources.c.id == records.c.source_id)
            .where(sources.c.source_key == "demo-v1", records.c.revision == 1)
        )
        assert db.scalar(count) == expected


def test_cross_owner_reference(db):
    other = db.scalar(users.insert().returning(users.c.id))
    source = db.scalar(select(sources.c.id))
    with pytest.raises(IntegrityError):
        db.execute(
            runs.insert().values(
                user_id=other, source_id=source, request_key="bad", status="running"
            )
        )


def test_missing_observation_rejected_at_commit(db):
    run = db.execute(select(runs)).mappings().first()
    db.execute(
        records.insert().values(
            user_id=run.user_id,
            source_id=run.source_id,
            run_id=run.id,
            kind="body",
            event_key=str(uuid4()),
            revision=1,
            quality="accepted",
            zone="UTC",
            operation="upsert",
            payload={},
        )
    )
    with pytest.raises(IntegrityError, match="Observation type mismatch"):
        db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_history_is_immutable(db):
    with pytest.raises(IntegrityError, match="Append a revision"):
        db.execute(body.update().values(weight_kg=100))


def test_reject_wrong_database_identity(db):

    with pytest.raises(RuntimeError, match="Unexpected database"):
        check_identity(db, Dataset.personal)


def test_invalid_forecast_interval(db):

    owner = db.scalar(select(profiles.c.user_id))
    run = db.scalar(
        forecast_runs.insert()
        .values(
            user_id=owner,
            model_version="test",
            cutoff_at=func.now(),
            zone="UTC",
            mode="live",
            status="ready",
            specification={},
        )
        .returning(forecast_runs.c.id)
    )
    with pytest.raises(IntegrityError, match="check constraint"):
        db.execute(
            points.insert().values(
                user_id=owner,
                run_id=run,
                horizon_days=7,
                target_date=func.current_date() + 7,
                predicted_kg=80,
                lower_kg=82,
                upper_kg=85,
                interval_level=0.9,
            )
        )
