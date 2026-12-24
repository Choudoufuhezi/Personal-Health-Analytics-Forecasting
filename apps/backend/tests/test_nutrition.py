import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.anyio
BASE = "/api/v1/nutrition/"
ZONE = "America/Vancouver"


async def save(client, day, revision=0, **totals):
    response = await client.put(
        BASE + day,
        params={"dataset": "demo", "expected_revision": revision},
        json={"zone": ZONE, **totals},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def analytics(client, view, start, end):
    response = await client.get("/api/v1/analytics/" + view, params={"start": start, "end": end})
    assert response.status_code == 200, response.text
    return response.json()


async def test_nutrition_only_days_and_paired_balance(client, db):
    monday, thursday = "2026-02-02", "2026-02-05"
    first = await save(
        client,
        monday,
        energy_intake_kcal=2100,
        reported_expenditure_kcal=2450,
        protein_g=95.25,
        carbohydrate_g=220,
        fat_g=78,
    )
    await save(client, "2026-02-03", energy_intake_kcal=0)
    await save(client, thursday, reported_expenditure_kcal=1900, fat_g=0)
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    a, b, c, d = await analytics(client, "daily", monday, thursday)
    assert a["nutrition_record_id"] == first["record_id"]
    assert a["energy_balance_kcal"] == -350 and a["expenditure_origin"] == "nutrition"
    assert a["protein_g"] == 95.25 and a["carbohydrate_g"] == 220
    assert b["energy_intake_kcal"] == 0 and not b["missing_intake"]
    assert b["energy_balance_kcal"] is None
    assert c["nutrition_record_id"] is None and c["missing_intake"]
    assert d["fat_g"] == 0 and d["energy_balance_kcal"] is None

    (week,) = await analytics(client, "weekly", monday, thursday)
    assert week["avg_energy_intake_kcal"] == 1050 and week["intake_days"] == 2
    assert week["avg_energy_balance_kcal"] == -350 and week["balance_days"] == 1
    assert week["avg_fat_g"] == 39 and week["fat_days"] == 2
    rows = await analytics(client, "quality", monday, thursday)
    coverage = {row["metric"]: row["observed_days"] for row in rows}
    assert coverage["balance"] == 1 and coverage["intake"] == 2 and coverage["protein"] == 1


async def test_replace_delete_and_restore(client, db):
    day = "2026-02-07"
    path = BASE + day
    initial = await save(client, day, energy_intake_kcal=1800, fat_g=80)
    assert (await client.get(path)).json() == initial
    updated = await save(client, day, 1, protein_g=100)
    assert updated["revision"] == 2 and updated["fat_g"] is None
    assert updated["record_id"] != initial["record_id"]
    assert (await client.delete(path + "?dataset=demo&expected_revision=1")).status_code == 409
    result = await client.delete(path + "?dataset=demo&expected_revision=2")
    assert result.status_code == 204 and result.headers["X-Revision"] == "3"
    missing = await client.get(path)
    assert missing.status_code == 404 and missing.headers["X-Revision"] == "3"
    assert await analytics(client, "daily", day, day) == []
    replay = await client.put(
        path + "?dataset=demo&expected_revision=0", json={"zone": ZONE, "protein_g": 20}
    )
    assert replay.status_code == 409
    restored = await save(client, day, 3, energy_intake_kcal=2000)
    assert restored["revision"] == 4
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(IntegrityError, match="Append a revision"):
        db.execute(
            text("DELETE FROM app.nutrition_daily WHERE record_id = :id"),
            {"id": initial["record_id"]},
        )


async def test_activity_expenditure_takes_precedence(client):
    day = "2025-01-01"
    original = (await client.get(BASE + day)).json()
    (before,) = await analytics(client, "daily", day, day)
    await save(
        client, day, original["revision"], energy_intake_kcal=2200, reported_expenditure_kcal=1
    )
    (after,) = await analytics(client, "daily", day, day)
    assert after["expenditure_origin"] == "activity"
    assert after["energy_balance_kcal"] == 2200 - before["energy_expenditure_kcal"]


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"protein_g": -1},
        {"carbohydrate_g": "NaN"},
        {"energy_intake_kcal": 1.123},
        {"fat_g": 0, "zone": "Bad/Zone"},
        {"protein_g": 1, "user_id": "other"},
    ],
)
async def test_invalid_totals(client, fields):
    response = await client.put(
        BASE + "2026-02-08?dataset=demo&expected_revision=0", json={"zone": ZONE, **fields}
    )
    assert response.status_code == 422


async def test_dataset_required(client):
    response = await client.put(
        BASE + "2026-02-08?expected_revision=0", json={"zone": ZONE, "protein_g": 1}
    )
    assert response.status_code == 422


async def test_trailing_energy_uses_calendar_days_and_paired_balance(client):
    await save(client, "2026-02-01", energy_intake_kcal=9000)
    await save(client, "2026-02-02", energy_intake_kcal=2000, reported_expenditure_kcal=2300)
    await save(client, "2026-02-04", energy_intake_kcal=0)
    await save(client, "2026-02-07", reported_expenditure_kcal=2100)
    await save(client, "2026-02-08", energy_intake_kcal=2200, reported_expenditure_kcal=2200)
    await save(client, "2026-02-09", energy_intake_kcal=8000)

    # Feb 1 is too old, Feb 9 is in the future. A one-day API range still sees Feb 2.
    (day,) = await analytics(client, "daily", "2026-02-08", "2026-02-08")
    assert day["intake_ma_7d"] == 1400 and day["intake_observations_7d"] == 3
    assert day["expenditure_ma_7d"] == 2200 and day["expenditure_observations_7d"] == 3
    assert day["balance_ma_7d"] == -150 and day["balance_observations_7d"] == 2
    assert day["expenditure_lag_1d"] == 2100 and day["intake_lag_1d"] is None
    assert day["sleep_ma_7d"] is None and day["sleep_observations_7d"] == 0
