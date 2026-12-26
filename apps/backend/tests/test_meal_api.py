from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from app.db import Dataset
from app.measurements.store import MeasurementStore
from app.schema_v1 import runs

pytestmark = pytest.mark.anyio
BASE = "/api/v1/meals"
DEMO = BASE + "?dataset=demo"


def meal():
    return {
        "consumed_at": "2025-01-02T02:00:00Z",
        "zone": "America/Vancouver",
        "meal_type": "dinner",
        "items": [
            {
                "food_name": "Soup",
                "confirmed_weight_g": 150,
                "energy_kcal_100g": 120,
                "protein_g_100g": 8,
                "fat_g_100g": 0,
            }
        ],
    }


async def create(client, data, **kwargs):
    response = await client.post(DEMO, json=data, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


async def test_meal_lifecycle(client, db):
    data = meal()
    daily = "/api/v1/nutrition/2025-01-01"
    before = await client.get(daily)
    listing = BASE + "?start=2025-01-01&end=2025-01-01"
    existing = (await client.get(listing)).json()
    original = await create(client, data)
    assert original["local_date"] == "2025-01-01"
    assert original["id"] == original["record_id"]
    assert original["totals"] == dict(
        energy_kcal="180.00", protein_g="12.00", fat_g="0.00", carbohydrate_g=None
    )
    url = BASE + "/" + original["id"]
    assert (await client.get(url)).json() == original
    other = await create(client, data)
    assert len((await client.get(listing)).json()) == len(existing) + 2
    assert len((await client.get(listing + "&limit=1&offset=1")).json()) == 1
    data["consumed_at"] = "2025-01-02T18:00:00"
    data["items"][0]["confirmed_weight_g"] = 200
    params = {"dataset": "demo", "expected_revision": 1}
    update = await client.put(url, params=params, json=data)
    assert update.status_code == 200, update.text
    revised = update.json()
    assert revised["id"] == original["id"] and revised["revision"] == 2
    assert revised["record_id"] != original["record_id"]
    assert revised["totals"]["energy_kcal"] == "240.00"
    remaining = (await client.get(listing)).json()
    assert other in remaining and original not in remaining
    assert (await client.put(url, params=params, json=data)).status_code == 409
    assert (await client.delete(url, params=params)).status_code == 409
    params["expected_revision"] = 2
    assert (await client.delete(url, params=params)).status_code == 204
    assert (await client.get(url)).status_code == 404
    assert (await client.get(listing)).json() == remaining
    assert revised not in (await client.get(BASE + "?start=2025-01-02")).json()
    assert (await client.get(daily)).json() == before.json()
    assert (
        db.scalar(
            text("SELECT count(*) FROM raw.source_records WHERE event_key=:key"),
            {"key": original["id"]},
        )
        == 3
    )
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_idempotent_meal(client):
    headers = {"Idempotency-Key": str(uuid4())}
    first = await create(client, meal(), headers=headers)
    assert await create(client, meal(), headers=headers) == first
    conflict = await client.post(DEMO, json=dict(meal(), meal_type="snack"), headers=headers)
    assert conflict.status_code == 409
    await client.delete(BASE + "/" + first["id"] + "?dataset=demo&expected_revision=1")
    assert (await client.post(DEMO, json=meal(), headers=headers)).status_code == 404


async def test_assisted_meal(client, db):
    data = meal()
    data["estimation"] = {
        "provider": "test",
        "model": "fixture",
        "estimated_at": "2025-01-02T02:00:00Z",
        "analysis": {
            "items": [{"food": "soup", "low_g": 80, "high_g": 110, "alternatives": []}],
            "uncertainties": [],
        },
    }
    data["items"][0].update(suggestion_index=0, fdc_id=123, retrieved_at="2025-01-02T02:03:00Z")
    data["items"].append(
        {"food_name": "Bread", "confirmed_weight_g": 50, "energy_kcal_100g": "100.01"}
    )
    first = await create(client, data)
    assert first["totals"]["protein_g"] is None
    assert Decimal(first["items"][1]["energy_kcal"]) == Decimal("50.005")
    url = BASE + "/" + first["id"] + "?dataset=demo&expected_revision=1"
    data["estimation"]["model"] = "changed"
    assert (await client.put(url, json=data)).status_code == 409
    del data["estimation"]
    data["items"].pop()
    revised = (await client.put(url, json=data)).json()
    assert revised["estimation"] == first["estimation"]
    assert len(revised["items"]) == 1
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize(
    "change",
    [
        {"confirmed_weight_g": 0},
        {"energy_kcal_100g": -1},
        {"energy_kcal": 999},
        {"suggestion_index": 0},
        {"fdc_id": 42},
        {"food_name": "  "},
        {"confirmed_weight_g": "NaN"},
    ],
)
async def test_bad_item(client, change):
    data = meal()
    before = (await client.get(BASE)).json()
    data["items"][0].update(change)
    assert (await client.post(DEMO, json=data)).status_code == 422
    assert (await client.get(BASE)).json() == before


async def test_access_and_validation(client):
    for method in ["GET", "POST", "PUT", "DELETE"]:
        url = BASE if method in ("GET", "POST") else BASE + "/" + str(uuid4())
        assert (await client.request(method, url + "?dataset=personal")).status_code == 401
    assert (await client.post(BASE, json=meal())).status_code == 422
    assert (await client.get(BASE + "?start=2025-02-01&end=2025-01-01")).status_code == 422
    for fields in [{"items": []}, {"zone": "unknown"}, {"consumed_at": "2025-11-02T01:30:00"}]:
        assert (await client.post(DEMO, json=dict(meal(), **fields))).status_code == 422


async def test_clock_adjustment_during_write(db):
    store = MeasurementStore(db, Dataset.demo, writing=True)
    source = store.source("manual:meal", "manual")
    run = store.start_run(source, str(uuid4()))
    db.execute(
        runs.update()
        .where(runs.c.id == run)
        .values(created_at=func.clock_timestamp() + text("interval '1 minute'"))
    )
    store.finish_run(run)
    saved = db.execute(select(runs).where(runs.c.id == run)).one()
    assert saved.finished_at == saved.created_at


async def test_multi_photo_snapshot(client):
    data = meal()
    info = dict(provider="gemini", model="sample", estimated_at="2025-01-02T02:03:00Z")
    photo = dict(info, item_count=20, uncertainty_count=0)
    suggestion = dict(food="Soup", low_g=80, high_g=180, alternatives=[])
    analysis = dict(
        items=[suggestion] * 21,
        uncertainties=["salt"],
        photos=[photo, dict(photo, item_count=1, uncertainty_count=1)],
    )
    data["estimation"] = dict(info, analysis=analysis)
    data["items"][0]["suggestion_index"] = 20
    saved = await create(client, data)
    url = BASE + "/" + saved["id"]
    result = (await client.get(url)).json()
    assert result["estimation"]["analysis"]["photos"][1]["item_count"] == 1
    assert result["items"][0]["suggestion_index"] == 20
    assert result["totals"]["energy_kcal"] == "180.00"
    data["items"][0]["suggestion_index"] = 21
    assert (await client.post(DEMO, json=data)).status_code == 422
    data["items"][0]["suggestion_index"] = 0
    photo["item_count"] = 19
    assert (await client.post(DEMO, json=data)).status_code == 422
    analysis["photos"] = [dict(photo, item_count=3)] * 7
    assert (await client.post(DEMO, json=data)).status_code == 422
    del analysis["photos"]
    assert (await client.post(DEMO, json=data)).status_code == 422
