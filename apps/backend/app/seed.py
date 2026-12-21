"""Fictional observations on a fixed calendar, independent of today's date."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from math import sin
from random import Random
from typing import NamedTuple
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from app.db import Dataset, check_identity
from app.schema_v1 import activity, body, records, runs, sleep, sources
from app.schema_v2 import nutrition

ZONE = "America/Vancouver"
START = date(2025, 1, 1)


SOURCE_KEY = "demo-v1"
DEVICE_OUTAGE = range(120, 125)
OBSERVATION_TABLES = {"body": body, "activity": activity, "sleep": sleep, "nutrition": nutrition}


class Observation(NamedTuple):
    kind: str
    day: date
    values: dict


def generate_observations() -> Iterator[Observation]:
    """Keep random draws in calendar order so the demo remains reproducible."""
    rng = Random(42)
    zone = ZoneInfo(ZONE)
    for day_index in range(365):
        day = START + timedelta(days=day_index)
        morning = datetime.combine(day, time(7, 30), zone)

        if rng.random() > 0.13:
            yield Observation("body", day, body_measurements(morning, day_index, rng))

        # Wearable outages do not affect manual body measurements.
        if day_index in DEVICE_OUTAGE:
            continue
        yield Observation("activity", day, daily_activity(day, rng))
        if rng.random() > 0.07:
            yield Observation("sleep", day, sleep_session(morning, rng))


def body_measurements(morning: datetime, day_index: int, rng: Random) -> dict:
    trend = 78 - day_index * 0.007 + sin(day_index / 26)
    return {
        "measured_at": morning,
        "weight_kg": round(trend + rng.gauss(0, 0.35), 2),
        "body_fat_pct": round(24 + rng.gauss(0, 0.55), 2),
        "skeletal_muscle_kg": round(31 + rng.gauss(0, 0.2), 2),
        "waist_cm": round(88 - day_index * 0.006 + rng.gauss(0, 0.5), 1),
        "methods": {
            "weight_kg": "measured",
            "body_fat_pct": "estimated",
            "skeletal_muscle_kg": "estimated",
            "waist_cm": "measured",
        },
    }


def daily_activity(day: date, rng: Random) -> dict:
    average_steps = 8000 if day.weekday() < 5 else 6000
    steps = max(0, round(rng.gauss(average_steps, 2300)))
    return {
        "local_date": day,
        "steps": steps,
        "distance_m": round(steps * 0.72, 2),
        "active_seconds": steps // 3,
        "energy_kcal": 1700 + steps // 20,
    }


def sleep_session(morning: datetime, rng: Random) -> dict:
    # Compute elapsed time in UTC across daylight-saving transitions.
    wake_time = morning.astimezone(UTC) - timedelta(minutes=rng.randint(0, 75))
    asleep_seconds = rng.randint(330, 510) * 60
    time_in_bed = timedelta(seconds=asleep_seconds, minutes=30)
    return {
        "started_at": wake_time - time_in_bed,
        "ended_at": wake_time,
        "asleep_seconds": asleep_seconds,
    }


def generate_nutrition() -> Iterator[Observation]:
    # Use a separate random stream to preserve all original demo values.
    rng = Random(77)
    for index in range(365):
        if index % 11 == 7:
            continue
        day = START + timedelta(days=index)
        protein = rng.randint(75, 135)
        carbs = rng.randint(180, 275)
        fat = rng.randint(55, 90)
        yield Observation(
            "nutrition",
            day,
            {
                "local_date": day,
                "energy_intake_kcal": 4 * (protein + carbs) + 9 * fat,
                "protein_g": protein,
                "carbohydrate_g": carbs,
                "fat_g": fat,
            },
        )


def create_demo_run(conn: Connection, owner: UUID, source_key: str) -> tuple[UUID, UUID]:
    source_id, run_id = uuid4(), uuid4()
    conn.execute(
        sources.insert().values(
            id=source_id,
            user_id=owner,
            source_key=source_key,
            label="Synthetic demo",
            kind="synthetic",
            priority=1,
        )
    )
    conn.execute(
        runs.insert().values(
            id=run_id,
            user_id=owner,
            source_id=source_id,
            request_key="seed-42",
            status="complete",
            finished_at=datetime.now(UTC),
        )
    )
    return source_id, run_id


def seed_demo(conn: Connection, owner: UUID) -> None:
    """Write the raw events and their typed observations in the caller's transaction."""
    check_identity(conn, Dataset.demo)
    # Keep the existence check and inserts exclusive until commit.
    conn.execute(text("SELECT pg_advisory_xact_lock(619002)"))
    seed_stream(conn, owner, SOURCE_KEY, generate_observations())
    seed_stream(conn, owner, "demo-nutrition-v1", generate_nutrition())


def seed_stream(
    conn: Connection, owner: UUID, source_key: str, observations: Iterator[Observation]
) -> None:
    existing_source = select(sources.c.id).where(
        sources.c.user_id == owner, sources.c.source_key == source_key
    )
    if conn.scalar(existing_source) is not None:
        return

    source_id, run_id = create_demo_run(conn, owner, source_key)
    events: list[dict] = []
    rows: dict[str, list[dict]] = {kind: [] for kind in OBSERVATION_TABLES}
    for kind, day, values in observations:
        record_id = uuid4()
        payload = {
            name: value.isoformat() if isinstance(value, date) else value
            for name, value in values.items()
        }
        events.append(
            {
                "id": record_id,
                "user_id": owner,
                "source_id": source_id,
                "run_id": run_id,
                "kind": kind,
                "event_key": day.isoformat(),
                "revision": 1,
                "operation": "upsert",
                "zone": ZONE,
                "quality": "accepted",
                "payload": payload,
            }
        )
        rows[kind].append({"record_id": record_id, "user_id": owner, **values})

    conn.execute(records.insert(), events)
    for kind, table in OBSERVATION_TABLES.items():
        if rows[kind]:
            conn.execute(table.insert(), rows[kind])
