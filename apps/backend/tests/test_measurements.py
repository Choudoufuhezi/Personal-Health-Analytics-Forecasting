from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.schema_v1 import profiles, records

pytestmark = pytest.mark.anyio
BASE = "/api/v1/body-measurements"
DEMO = BASE + "?dataset=demo"
CSV = "/api/v1/import/csv?dataset=demo"
EXAMPLE = {
    "measured_at": "2025-06-01T08:00:00",
    "zone": "America/Vancouver",
    "weight_kg": 80,
    "methods": {"weight_kg": "measured"},
}


async def test_create_retry_edit_and_delete(client, db):
    db.execute(profiles.update().values(height_cm=200, hide_weight=False))
    headers = {"Idempotency-Key": str(uuid4())}
    created = await client.post(DEMO, json=EXAMPLE, headers=headers)
    assert created.status_code == 201, created.text
    original = created.json()
    assert original["revision"] == 1 and original["bmi"] == "20.00"
    assert original["measured_at"] == "2025-06-01T15:00:00Z"
    assert (await client.post(DEMO, json=EXAMPLE, headers=headers)).json() == original
    changed = {**EXAMPLE, "weight_kg": 81}
    assert (await client.post(DEMO, json=changed, headers=headers)).status_code == 409
    path = f"{BASE}/{original['id']}"
    assert (await client.get(path)).json() == original
    first = path + "?dataset=demo&expected_revision=1"
    edited = await client.put(first, json=changed)
    assert edited.status_code == 200
    assert edited.json()["revision"] == 2 and edited.json()["id"] == original["id"]
    assert (await client.put(first, json=changed)).status_code == 409
    assert (await client.delete(first)).status_code == 409
    assert (await client.delete(path + "?dataset=demo&expected_revision=2")).status_code == 204
    assert (await client.get(path)).status_code == 404
    assert (await client.post(DEMO, json=EXAMPLE, headers=headers)).status_code == 404
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    history = (
        select(records.c.operation)
        .where(
            records.c.event_key
            == select(records.c.event_key).where(records.c.id == original["id"]).scalar_subquery()
        )
        .order_by(records.c.revision)
    )
    assert db.scalars(history).all() == ["upsert", "upsert", "delete"]


async def test_list_current_only(client, db):
    event = {**EXAMPLE, "measured_at": "2031-05-02T12:00:00Z"}
    created = (await client.post(DEMO, json=event)).json()
    path = f"{BASE}/{created['id']}?dataset=demo&expected_revision="
    db.execute(profiles.update().values(height_cm=200, hide_weight=True))
    updated = await client.put(path + "1", json={**event, "weight_kg": 82})
    assert updated.json()["bmi"] is None
    first_page = (await client.get(BASE + "?limit=1")).json()
    assert first_page == [updated.json()]
    assert (await client.get(BASE + "?limit=1&offset=1")).json()[0]["id"] != created["id"]
    assert (await client.delete(path + "2")).status_code == 204
    assert (await client.get(BASE + "?limit=1")).json()[0]["id"] != created["id"]


@pytest.mark.parametrize(
    "changes",
    [
        {"weight_kg": -2},
        {"weight_kg": None, "methods": {}},
        {"body_fat_pct": 101},
        {"measured_at": "2025-03-09T02:30:00"},
        {"measured_at": "2025-11-02T01:30:00"},
        {"zone": "invalid/zone"},
        {"weight_kg": 1.2345},
        {"user_id": "other"},
        {"methods": {"waist_cm": "estimated"}},
    ],
)
async def test_invalid_measurements(client, changes):
    assert (await client.post(DEMO, json={**EXAMPLE, **changes})).status_code == 422


async def test_explicit_offset_and_required_dataset(client):
    data = {**EXAMPLE, "measured_at": "2025-11-02T01:30:00-08:00"}
    assert (await client.post(BASE, json=data)).status_code == 422
    assert (await client.post(DEMO, json=data)).json()["measured_at"] == "2025-11-02T09:30:00Z"


async def upload(client, content):
    return await client.post(CSV, content=content, headers={"content-type": "text/csv"})


async def test_csv_partial_replay_and_reordered_file(client, db):
    header = "event_id,measured_at,weight_kg,weight_kg_method\n"
    good = "sample,2025-04-05T12:00Z,74.5,measured\n"
    invalid = "bad,2025-04-06T12:00Z,-1,measured\n"
    conflict = good.replace("74.5", "80")
    data = header + good + invalid + good + conflict
    response = await upload(client, data)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "partial"
    assert (result["accepted"], result["duplicates"], result["rejected"]) == (1, 1, 2)
    assert [issue["code"] for issue in result["issues"]] == [
        "invalid_measurement",
        "duplicate",
        "conflict",
    ]
    assert (await upload(client, data)).json() == result
    assert (await client.get("/api/v1/ingestion-runs/" + result["run_id"])).json() == result
    reordered = (await upload(client, header + invalid + good)).json()
    assert reordered["accepted"] == 0 and reordered["duplicates"] == 1
    rid = result["measurement_ids"][0]
    deleted = await client.delete(f"{BASE}/{rid}?dataset=demo&expected_revision=1")
    assert deleted.status_code == 204
    retry = (await upload(client, header + good)).json()
    assert retry["issues"][0]["code"] == "deleted"
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_csv_limits_and_format(client):
    assert (await client.post(CSV, json={})).status_code == 415
    assert (await upload(client, "x" * 1048577)).status_code == 413
    header = "measured_at,weight_kg\n"
    assert (await upload(client, header + "x,3\n" * 1001)).status_code == 413
    for invalid in (
        b"\xff",
        "measured_at,weight\nx,1",
        header,
        "measured_at,weight_kg,weight_kg\na,b,c",
    ):
        assert (await upload(client, invalid)).status_code == 422
    failed = (await upload(client, header + "bad,70\n")).json()
    assert failed["status"] == "failed" and failed["accepted"] == 0


async def test_csv_canonical_time_and_missing_values(client, db):
    db.execute(profiles.update().values(timezone="America/Vancouver"))
    response = await upload(
        client, "measured_at,waist_cm,weight_kg\n2026-07-01T08:00,92,\n2026-07-01T15:00Z,92.00,\n"
    )
    result = response.json()
    assert result["accepted"] == result["duplicates"] == 1
    path = BASE + "/" + result["measurement_ids"][0]
    saved = (await client.get(path)).json()
    assert saved["methods"] == {"waist_cm": "unknown"}
    assert saved["weight_kg"] is None and saved["bmi"] is None
    assert saved["source"] == "csv:body"
