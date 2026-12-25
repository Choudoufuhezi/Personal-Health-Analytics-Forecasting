from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.schema_v1 import activity, profiles, records, runs, sleep, sources

pytestmark = pytest.mark.anyio
BASE = "/api/v1/analytics"
BODY = "/api/v1/body-measurements"


async def read(client, view, start, end):
    response = await client.get(f"{BASE}/{view}", params={"start": start, "end": end})
    assert response.status_code == 200, response.text
    return response.json()


async def weigh(client, day, weight, method="measured"):
    data = {
        "measured_at": f"{day}T08:00:00Z",
        "zone": "UTC",
        "weight_kg": weight,
        "methods": {"weight_kg": method},
    }
    response = await client.post(BODY + "?dataset=demo", json=data)
    assert response.status_code == 201
    return response.json()["id"]


async def test_calendar_and_pre_filter_windows(client):
    await weigh(client, "2026-04-01", 90)
    await weigh(client, "2026-04-02", 80)
    await weigh(client, "2026-04-02", 84)
    await weigh(client, "2026-04-02", 150, "estimated")
    await weigh(client, "2026-04-04", 100, "unknown")
    await weigh(client, "2026-04-08", 78)

    daily = await read(client, "daily", "2026-04-01", "2026-04-08")
    assert len(daily) == 8
    assert daily[1]["weight_kg"] == 82
    assert daily[1]["measurement_count"] == 3 and daily[1]["other_weight_count"] == 1
    assert daily[2]["weight_kg"] is None and daily[2]["missing_weight"]
    assert daily[3]["weight_kg"] is None

    # April 1 is outside the moving window but is the exact seven-day lag.
    (trend,) = await read(client, "body-trends", "2026-04-08", "2026-04-08")
    assert trend["weight_observations_7d"] == 2
    assert trend["weight_ma_7d"] == trend["weight_median_7d"] == 80
    assert trend["weight_std_7d"] == pytest.approx(8**0.5)
    assert trend["weight_change_7d"] == -12 and trend["weight_change_30d"] is None
    assert trend["weight_observations_14d"] == trend["weight_observations_30d"] == 3

    quality = await read(client, "quality", "2026-04-01", "2026-04-08")
    weight = next(row for row in quality if row["metric"] == "weight")
    assert weight["coverage_pct"] == 37.5 and weight["missing_days"] == 5


async def test_missing_runs_respect_selected_dates_and_zero(client, db):
    for n in [1, 4, 6, 10]:
        day = date(2026, 7, n)
        add_record(db, activity, "activity", day, local_date=day, steps=0)

    quality = await read(client, "quality", "2026-07-03", "2026-07-09")
    rows = {row["metric"]: row for row in quality}
    steps = rows["steps"]
    assert steps["observed_days"] == 2 and steps["expected_days"] == 7
    assert steps["last_observed"] == "2026-07-06"
    assert steps["longest_gap_days"] == 3
    assert steps["gaps"] == [
        {"start": "2026-07-03", "end": "2026-07-03", "days": 1},
        {"start": "2026-07-05", "end": "2026-07-05", "days": 1},
        {"start": "2026-07-07", "end": "2026-07-09", "days": 3},
    ]
    assert rows["sleep"]["last_observed"] is None
    assert rows["sleep"]["longest_gap_days"] == 7
    assert len(rows["sleep"]["gaps"]) == 1
    single = await read(client, "quality", "2026-07-04", "2026-07-04")
    complete = next(row for row in single if row["metric"] == "steps")
    assert complete["longest_gap_days"] == 0 and complete["gaps"] == []
    assert await read(client, "quality", "2026-07-11", "2026-07-12") == []


async def test_correction_changes_date_then_deletion_hides_all_versions(client):
    measurement_id = await weigh(client, "2026-03-01", 80)
    path = f"{BODY}/{measurement_id}?dataset=demo&expected_revision="
    response = await client.put(
        path + "1",
        json={
            "measured_at": "2026-03-03T01:00Z",
            "zone": "America/Vancouver",
            "weight_kg": 76,
            "methods": {"weight_kg": "measured"},
        },
    )
    assert response.status_code == 200
    events = await read(client, "daily", "2026-03-01", "2026-03-02")
    assert [day["weight_kg"] for day in events] == [None, 76]
    assert (await client.delete(path + "2")).status_code == 204
    assert not any(
        day["weight_kg"] for day in await read(client, "daily", "2026-03-01", "2026-03-02")
    )


def add_record(db, table, kind, day, priority=0, **values):
    owner = db.scalar(select(profiles.c.user_id))
    source_id, run_id, record_id = uuid4(), uuid4(), uuid4()
    db.execute(
        sources.insert().values(
            id=source_id,
            user_id=owner,
            kind="manual",
            source_key=str(source_id),
            label="Fictional test",
            priority=priority,
        )
    )
    db.execute(
        runs.insert().values(
            id=run_id,
            user_id=owner,
            source_id=source_id,
            request_key="test",
            status="complete",
            finished_at=datetime.now(UTC),
        )
    )
    db.execute(
        records.insert().values(
            id=record_id,
            user_id=owner,
            source_id=source_id,
            run_id=run_id,
            kind=kind,
            event_key=day.isoformat(),
            revision=1,
            operation="upsert",
            zone="UTC",
            payload={},
            quality="accepted",
        )
    )
    db.execute(table.insert().values(user_id=owner, record_id=record_id, **values))
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    db.execute(text("SET CONSTRAINTS ALL DEFERRED"))


async def test_source_priority_zero_and_weekly_counts(client, db):
    day = date(2026, 5, 4)
    add_record(
        db, activity, "activity", day, priority=3, local_date=day, steps=9100, distance_m=7000
    )
    add_record(db, activity, "activity", day, priority=1, local_date=day, steps=0)
    (entry,) = await read(client, "daily", day, day)
    assert entry["steps"] == 0 and entry["distance_km"] is None
    assert not entry["missing_activity"]
    (week,) = await read(client, "weekly", day, day)
    assert week["week_start"] == day.isoformat()
    assert week["steps_days"] == 1 and week["total_steps"] == 0 and week["avg_sleep_hours"] is None


async def test_activity_features_cross_a_missing_day(client, db):
    first = date(2026, 5, 4)
    last = first + timedelta(days=2)
    add_record(db, activity, "activity", first, local_date=first, steps=0, active_seconds=900)
    add_record(db, activity, "activity", last, local_date=last, steps=4000)

    (row,) = await read(client, "daily", last, last)
    assert row["steps_ma_7d"] == 2000 and row["steps_observations_7d"] == 2
    assert row["active_minutes_ma_7d"] == 15 and row["active_minutes_observations_7d"] == 1
    assert row["steps_lag_1d"] is None


async def test_overlapping_sleep_and_unknown_duration(client, db):
    start = datetime(2026, 6, 1, 23, tzinfo=UTC)
    # Two touching sessions, a nested pair, then one session without duration.
    for offset, hours, seconds in [
        (0, 8, 25000),
        (8, 1, 3000),
        (24, 8, 26000),
        (25, 1, 600),
        (48, 7, None),
    ]:
        begin = start + timedelta(hours=offset)
        end = begin + timedelta(hours=hours)
        add_record(
            db, sleep, "sleep", end.date(), started_at=begin, ended_at=end, asleep_seconds=seconds
        )
    valid, overlap, incomplete = await read(client, "daily", "2026-06-02", "2026-06-04")
    assert valid["sleep_hours"] == pytest.approx(28000 / 3600)
    assert valid["sleep_session_count"] == 2 and not valid["has_overlap"]
    assert overlap["has_overlap"] and overlap["sleep_hours"] is None
    assert incomplete["incomplete_sleep"] and incomplete["sleep_hours"] is None
    assert incomplete["sleep_observations_7d"] == 1
    assert incomplete["sleep_ma_7d"] == pytest.approx(valid["sleep_hours"])
    assert incomplete["sleep_lag_1d"] is None


@pytest.mark.parametrize("view", ["daily", "body-trends", "weekly", "quality"])
async def test_invalid_range_and_dataset(client, view):
    assert (await client.get(f"{BASE}/{view}?start=2026-03-02&end=2026-03-01")).status_code == 422
    assert (await client.get(f"{BASE}/{view}?dataset=unknown")).status_code == 422


async def test_snapshot_precedes_source_revisions(client):
    path = BASE + "/forecast-features"
    cutoff = {"cutoff_at": "1900-01-01T00:00:00Z"}
    assert (await client.get(path, params=cutoff)).status_code == 422
    assert (await client.get(path, params={**cutoff, "end": "2025-12-31"})).json() == []
    assert (await client.get(path, params={"end": "2025-01-01"})).json()
    assert (await client.get(path, params={"dataset": "personal"})).status_code == 401
