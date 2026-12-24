import json
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app import google_health
from app.db import Dataset
from app.fitbit_records import weight_samples, weight_values
from app.fitbit_sync import checkpoint, publish, sync_start
from app.google_health import HealthReader
from app.measurements.store import MeasurementStore

DAY = date(2026, 4, 6)
END = DAY + timedelta(days=7)


@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr(google_health.time, "sleep", lambda _: None)
    monkeypatch.setattr(google_health, "health_access_token", lambda permission: "fixture")

    def create(handler):
        return HealthReader(httpx.Client(transport=httpx.MockTransport(handler)))

    return create


def test_refresh_retry_and_page_token(reader):
    replies = iter(
        [
            httpx.Response(401),
            httpx.Response(429),
            httpx.Response(200, json={"nextPageToken": "two", "rollupDataPoints": [1]}),
            httpx.Response(200, json={"rollupDataPoints": [2]}),
        ]
    )
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return next(replies)

    assert list(reader(handler).points("steps", DAY, END)) == [1, 2]
    assert requests[-1] == {**requests[0], "pageToken": "two"}


def test_failed_page_and_denied_sleep(reader):
    replies = iter(
        [httpx.Response(200, json={"nextPageToken": "next"})]
        + [httpx.Response(503) for _ in range(4)]
    )
    with pytest.raises(HTTPException) as failure:
        list(reader(lambda _: next(replies)).points("distance", DAY, END))
    assert failure.value.status_code == 503
    with pytest.raises(HTTPException) as denied:
        list(reader(lambda _: httpx.Response(403)).points("sleep", DAY, END))
    assert denied.value.status_code == 403


def test_backfill_windows(reader):
    windows = []

    def handler(request):
        windows.append(json.loads(request.content)["range"])
        return httpx.Response(200, json={})

    start = sync_start(END, None, True)
    list(reader(handler).points("total-calories", start, END))
    assert len(windows) == 7
    assert all(a["end"] == b["start"] for a, b in zip(windows, windows[1:], strict=False))
    assert sync_start(END, END, False) == DAY
    assert sync_start(END, start, False) == start


def test_replay_and_correction_preserve_other_metrics(db):
    store = MeasurementStore(db, Dataset.demo, writing=True)
    key = DAY.isoformat()
    activity = {
        "steps": {"steps": {"countSum": "1000"}},
        "distance": {"distance": {"millimetersSum": "750000"}},
        "active-minutes": {
            "activeMinutes": {
                "activeMinutesRollupByActivityLevel": [
                    {"activityLevel": "LIGHT", "activeMinutesSum": "20"},
                    {"activityLevel": "MODERATE", "activeMinutesSum": "5"},
                    {"activityLevel": "VIGOROUS", "activeMinutesSum": "3"},
                ]
            }
        },
    }
    session = {
        "sleep": {
            "interval": {"startTime": "2026-04-06T05:00:00Z", "endTime": "2026-04-06T14:00:00Z"},
            "summary": {"minutesAsleep": "430"},
        }
    }
    batches = {"activity": {key: activity}, "sleep": {"fictional": session}}
    starts = {"activity": DAY, "sleep": DAY}
    publish(store, "fixture", END, starts, batches)
    replay = publish(store, "fixture", END, starts, batches)
    assert replay["streams"]["activity"]["unchanged"] == 1
    assert replay["streams"]["sleep"]["unchanged"] == 1
    batches["activity"][key] = {"steps": {"steps": {"countSum": "0"}}}
    correction = publish(store, "fixture", END, starts, batches)
    assert correction["streams"]["activity"]["changed"] == 1
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    row = db.execute(
        text("""
        select steps, distance_km, active_minutes, sleep_hours
        from analytics.mart_daily_health where date=:day
    """),
        {"day": DAY},
    ).one()
    assert row.steps == 0 and float(row.distance_km) == 0.75 and row.active_minutes == 8
    assert float(row.sleep_hours) == pytest.approx(430 / 60)
    assert checkpoint(store, "fixture")["sleep"][0] == END
    with pytest.raises(HTTPException):
        checkpoint(store, "different")


@pytest.mark.anyio
async def test_login_required_for_sync(client):
    response = await client.post("/api/v1/google/sync")
    assert response.status_code in (401, 403)


def test_weight_filter_and_pagination(reader):
    sample = {
        "dataPointName": "users/me/dataTypes/weight/dataPoints/test",
        "weight": {
            "sampleTime": {"physicalTime": "2026-03-09T06:00:00Z"},
            "weightGrams": 76220,
            "notes": "private",
        },
    }

    def handler(request):
        assert request.method == "GET" and request.url.path.endswith("/weight/dataPoints:reconcile")
        params = request.url.params
        assert params["filter"] == (
            'weight.sample_time.physical_time >= "2026-03-08T08:00:00Z" AND '
            'weight.sample_time.physical_time < "2026-03-09T07:00:00Z"'
        )
        if "pageToken" not in params:
            return httpx.Response(200, json={"nextPageToken": "second"})
        return httpx.Response(200, json={"dataPoints": [sample, sample]})

    api = HealthReader(reader(handler).client, "America/Vancouver")
    batch = weight_samples(api, date(2026, 3, 8), date(2026, 3, 9))
    assert set(api.tokens) == {"weight"}
    assert list(batch.values()) == [{"physicalTime": "2026-03-09T06:00:00Z", "weightGrams": 76220}]


@pytest.mark.parametrize("grams", [0, -1, 1_000_001, "NaN"])
def test_invalid_weight(grams):
    with pytest.raises(ValueError):
        weight_values({"physicalTime": "2026-04-06T18:00:00Z", "weightGrams": grams})


def test_weight_replay_correction_and_local_deletion(db):
    store = MeasurementStore(db, Dataset.demo, writing=True)
    sample = {"physicalTime": "2026-04-06T18:00:00Z", "weightGrams": 76220}

    def send():
        batch = {"weight": {"sample-a": sample}}
        return publish(store, "fixture", END, {"weight": DAY}, batch)["streams"]["weight"]

    assert send()["added"] == 1
    assert send()["unchanged"] == 1
    assert checkpoint(store, "fixture")["weight"][0] == END
    current = store.list_current(1, 0)[0]
    assert current.weight_kg == Decimal("76.220")
    sample["weightGrams"] = 76100
    assert send()["changed"] == 1
    assert store.get(current.id).revision == 2
    daily = text("select weight_kg from analytics.mart_daily_health where date=:day")
    assert float(db.scalar(daily, {"day": DAY})) == pytest.approx(76.1)
    store.revise(current.id, 2, None)
    assert send()["unchanged"] == 1
    assert db.scalar(daily, {"day": DAY}) is None
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
