from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app import main
from app.db import Dataset, engine
from app.schema_v1 import (
    activity,
    body,
    metadata,
    profiles,
    records,
    runs,
    schemas,
    sleep,
    sources,
    users,
)
from app.seed import seed_demo


@pytest.fixture
def db():
    with engine(Dataset.demo).connect() as conn:
        with conn.begin() as transaction:
            yield conn
            transaction.rollback()


def test_migration(db):
    assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0001"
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
    assert db.scalar(select(func.count()).select_from(activity)) == 360
    assert 250 < db.scalar(select(func.count()).select_from(body)) < 365
    assert 250 < db.scalar(select(func.count()).select_from(sleep)) < 365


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


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://localhost"
    ) as session:
        yield session


@pytest.mark.anyio
async def test_profile_replacement_rolled_back(db, monkeypatch, client):
    class Store:
        @contextmanager
        def begin(self):
            yield db

    monkeypatch.setattr(main, "engine", lambda dataset: Store())
    path = "/api/v1/profile"
    assert (await client.get("/health")).json() == {"status": "ok"}
    assert (await client.get(path)).json()["dataset"] == "demo"
    assert (await client.put(path, json={})).status_code == 422
    response = await client.put(
        path + "?dataset=demo",
        json={"display_name": "Example", "height_cm": 175, "timezone": "UTC"},
    )
    assert response.status_code == 200
    assert (await client.get(path)).json()["display_name"] == "Example"
    assert (await client.get(path + "?dataset=other")).status_code == 422
    for invalid in ({"timezone": "Mars/Base"}, {"height_cm": 0}, {"user_id": "override"}):
        assert (await client.put(path + "?dataset=demo", json=invalid)).status_code == 422
    assert (
        await client.put(path + "?dataset=demo", headers={"origin": "https://example.org"}, json={})
    ).status_code == 403
    assert (await client.get(path, headers={"host": "example.org"})).status_code == 400


def test_reject_wrong_database_identity(db):
    from app.db import check_identity

    with pytest.raises(RuntimeError, match="Unexpected database"):
        check_identity(db, Dataset.personal)


def test_invalid_forecast_interval(db):
    from app.schema_v1 import forecast_runs, points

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
