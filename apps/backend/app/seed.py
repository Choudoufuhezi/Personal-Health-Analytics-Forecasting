"""Fictional observations on a fixed calendar, independent of today's date."""

from datetime import UTC, date, datetime, time, timedelta
from math import sin
from random import Random
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from app.db import Dataset, check_identity
from app.schema_v1 import activity, body, records, runs, sleep, sources

ZONE = "America/Vancouver"
START = date(2025, 1, 1)


def seed_demo(conn: Connection, owner: UUID) -> None:
    check_identity(conn, Dataset.demo)
    conn.execute(text("SELECT pg_advisory_xact_lock(619002)"))
    if conn.scalar(
        select(sources.c.id).where(sources.c.user_id == owner, sources.c.source_key == "demo-v1")
    ):
        return
    source, run = uuid4(), uuid4()
    conn.execute(
        sources.insert().values(
            id=source,
            user_id=owner,
            source_key="demo-v1",
            label="Synthetic demo",
            kind="synthetic",
            priority=1,
        )
    )
    conn.execute(
        runs.insert().values(
            id=run,
            user_id=owner,
            source_id=source,
            request_key="seed-42",
            status="complete",
            finished_at=datetime.now(UTC),
        )
    )
    rng = Random(42)
    zone = ZoneInfo(ZONE)
    events: list[dict] = []
    rows: dict[str, list[dict]] = {"body": [], "activity": [], "sleep": []}

    def add(kind: str, day: date, values: dict) -> None:
        rid = uuid4()
        payload = {k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()}
        events.append(
            dict(
                id=rid,
                user_id=owner,
                source_id=source,
                run_id=run,
                kind=kind,
                event_key=day.isoformat(),
                revision=1,
                operation="upsert",
                zone=ZONE,
                quality="accepted",
                payload=payload,
            )
        )
        rows[kind].append(dict(record_id=rid, user_id=owner, **values))

    for i in range(365):
        day = START + timedelta(days=i)
        morning = datetime.combine(day, time(7, 30), zone)
        if rng.random() > 0.13:
            weight = round(78 - i * 0.007 + sin(i / 26) + rng.gauss(0, 0.35), 2)
            add(
                "body",
                day,
                dict(
                    measured_at=morning,
                    weight_kg=weight,
                    body_fat_pct=round(24 + rng.gauss(0, 0.55), 2),
                    skeletal_muscle_kg=round(31 + rng.gauss(0, 0.2), 2),
                    waist_cm=round(88 - i * 0.006 + rng.gauss(0, 0.5), 1),
                    methods=dict(
                        weight_kg="measured",
                        body_fat_pct="estimated",
                        skeletal_muscle_kg="estimated",
                        waist_cm="measured",
                    ),
                ),
            )
        if 120 <= i < 125:
            continue
        steps = max(0, round(rng.gauss(8000 if day.weekday() < 5 else 6000, 2300)))
        add(
            "activity",
            day,
            dict(
                local_date=day,
                steps=steps,
                distance_m=round(steps * 0.72, 2),
                active_seconds=steps // 3,
                energy_kcal=1700 + steps // 20,
            ),
        )
        if rng.random() > 0.07:
            end = morning.astimezone(UTC) - timedelta(minutes=rng.randint(0, 75))
            asleep = rng.randint(330, 510) * 60
            add(
                "sleep",
                day,
                dict(
                    started_at=end - timedelta(seconds=asleep + 1800),
                    ended_at=end,
                    asleep_seconds=asleep,
                ),
            )
    conn.execute(records.insert(), events)
    for kind, table in (("body", body), ("activity", activity), ("sleep", sleep)):
        conn.execute(table.insert(), rows[kind])
