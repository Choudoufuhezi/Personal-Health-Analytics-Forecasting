"""Exercise the live dbt views through the demo API in rollback-only transactions."""

import pytest

pytestmark = pytest.mark.anyio
MEALS = "/api/v1/meals"
MONDAY = "2026-02-02"
TUESDAY = "2026-02-03"
REPORT = f"/api/v1/nutrition/{MONDAY}"
ZONE = "America/Vancouver"


async def analytics(client, view="daily", end=MONDAY):
    result = await client.get(f"/api/v1/analytics/{view}", params={"start": MONDAY, "end": end})
    assert result.status_code == 200, result.text
    return result.json()


async def log(client, *items):
    response = await client.post(
        MEALS + "?dataset=demo",
        json={
            "consumed_at": "2026-02-03T02:30:00Z",  # Monday evening in Vancouver
            "zone": ZONE,
            "meal_type": "dinner",
            "items": items,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def portion(**nutrients):
    return {"food_name": "Sample", "confirmed_weight_g": 50, **nutrients}


async def test_energy_rounding_grain(client):
    # R1-09. Two half ties total exactly 100.01 before either layer rounds.
    half = portion(energy_kcal_100g="100.01")
    first = await log(client, half)
    (day,) = await analytics(client)
    assert first["totals"]["energy_kcal"] == "50.00"
    assert day["energy_intake_kcal"] == 50.01
    await log(client, half)
    (day,) = await analytics(client)
    assert day["energy_intake_kcal"] == 100.01


async def test_meal_only_days_and_revisions(client):
    food = portion(energy_kcal_100g=200, fat_g_100g=0, protein_g_100g=4)
    first = await log(client, food, food)
    second = await log(client, portion(energy_kcal_100g=121.5, fat_g_100g=0))
    (day,) = await analytics(client)
    assert day["date"] == MONDAY and day["nutrition_source"] == "meals"
    assert day["nutrition_record_id"] is None
    assert set(day["meal_record_ids"]) == {first["record_id"], second["record_id"]}
    assert day["energy_intake_kcal"] == 260.75
    assert day["fat_g"] == 0 and day["protein_g"] is None
    assert day["energy_balance_kcal"] is None

    url = MEALS + "/" + second["id"]
    params = {"dataset": "demo", "expected_revision": 1}
    moved = await client.put(
        url,
        params=params,
        json={
            "consumed_at": TUESDAY + "T12:00",
            "zone": ZONE,
            "meal_type": "lunch",
            "items": [portion(energy_kcal_100g=0)],
        },
    )
    assert moved.status_code == 200, moved.text
    monday, tuesday = await analytics(client, end=TUESDAY)
    assert monday["energy_intake_kcal"] == 200 and monday["protein_g"] == 4
    assert tuesday["meal_record_ids"] == [moved.json()["record_id"]]
    assert tuesday["energy_intake_kcal"] == 0 and not tuesday["missing_intake"]
    (week,) = await analytics(client, "weekly", TUESDAY)
    assert week["avg_energy_intake_kcal"] == 100 and week["intake_days"] == 2
    rows = await analytics(client, "quality", TUESDAY)
    coverage = {row["metric"]: row["observed_days"] for row in rows}
    assert coverage["intake"] == 2 and coverage["protein"] == 1

    params["expected_revision"] = 2
    assert (await client.delete(url, params=params)).status_code == 204
    assert await analytics(client, end=TUESDAY) == [monday]


async def test_whole_day_precedence_and_expenditure_fallback(client):
    meal = await log(client, portion(energy_kcal_100g=240, protein_g_100g=12))
    params = {"dataset": "demo", "expected_revision": 0}
    report = {"zone": ZONE, "reported_expenditure_kcal": 2000}
    result = await client.put(REPORT, params=params, json=report)
    assert result.status_code == 200, result.text
    (day,) = await analytics(client)
    assert day["nutrition_record_id"] == result.json()["record_id"]
    assert day["meal_record_ids"] == [meal["record_id"]]
    assert day["energy_intake_kcal"] == 120 and day["protein_g"] == 6
    assert day["energy_expenditure_kcal"] == 2000
    assert day["energy_balance_kcal"] is None
    (week,) = await analytics(client, "weekly")
    assert week["balance_days"] == 0 and week["avg_energy_balance_kcal"] is None

    review = REPORT + "/review?dataset=demo"
    snapshot = (await client.get(review)).json()
    approved = await client.put(review, json={**snapshot, "complete": True})
    assert approved.status_code == 200
    assert (await analytics(client))[0]["energy_balance_kcal"] == -1880
    (week,) = await analytics(client, "weekly")
    assert week["balance_days"] == 1 and week["avg_energy_balance_kcal"] == -1880
    reopened = await client.put(review, json={**approved.json(), "complete": False})
    assert reopened.status_code == 200
    assert (await analytics(client))[0]["energy_balance_kcal"] is None

    params["expected_revision"] = 1
    result = await client.put(REPORT, params=params, json={**report, "energy_intake_kcal": 0})
    assert result.status_code == 200, result.text
    (day,) = await analytics(client)
    assert day["energy_intake_kcal"] == 0 and day["protein_g"] == 6
    assert day["energy_balance_kcal"] == -2000 and day["nutrition_source"] == "mixed"
    assert day["meal_record_ids"] == [meal["record_id"]]

    params["expected_revision"] = 2
    complete = {**report, "energy_intake_kcal": 5, "protein_g": 0}
    result = await client.put(REPORT, params=params, json=complete)
    assert result.status_code == 200, result.text
    (day,) = await analytics(client)
    assert day["energy_intake_kcal"] == 5 and day["protein_g"] == 0
    assert day["meal_record_ids"] is None

    params["expected_revision"] = 3
    assert (await client.delete(REPORT, params=params)).status_code == 204
    (day,) = await analytics(client)
    assert day["energy_intake_kcal"] == 120 and day["energy_balance_kcal"] is None


async def test_reviewed_intake_and_forecast_cutoff(client, db):
    from datetime import timedelta

    from sqlalchemy import text

    url = REPORT + "/review?dataset=demo"
    await log(client, portion(energy_kcal_100g=240))
    (day,) = await analytics(client, "forecast-features")
    assert day["nutrition_logging_status"] == "partial"
    assert day["signals"]["intake"]["value"] is None
    snapshot = (await client.get(url)).json()
    assert snapshot["kcal"] == 120
    snapshot["complete"] = True
    saved = await client.put(url, json=snapshot)
    assert saved.status_code == 200, saved.text
    assert (await analytics(client))[0]["nutrition_logging_status"] == "complete"
    (day,) = await analytics(client, "forecast-features")
    assert day["signals"]["intake"]["value"] == 120
    instant = db.scalar(text("select max(created_at) from app.meal_day_reviews"))
    result = await client.get(
        "/api/v1/analytics/forecast-features",
        params={
            "start": MONDAY,
            "end": MONDAY,
            "cutoff_at": (instant - timedelta(microseconds=1)).isoformat(),
        },
    )
    assert result.json()[0]["nutrition_logging_status"] == "partial"
    assert (await client.put(url, json=snapshot)).status_code == 409
    reopen = await client.put(url, json={**saved.json(), "complete": False})
    assert not reopen.json()["complete"]
    current = (await client.put(url, json={**reopen.json(), "complete": True})).json()
    await log(client, portion(energy_kcal_100g=50))
    assert (await analytics(client))[0]["nutrition_logging_status"] == "partial"
    assert (await client.put(url, json=current)).status_code == 409


async def test_balance_waits_for_profile_midnight(client, db):
    from datetime import timedelta

    from sqlalchemy import text

    # The same date is today in UTC-12 and already over in UTC+14.
    db.execute(text("update app.user_profiles set timezone='Etc/GMT+12'"))
    today = db.scalar(text("select (now() at time zone 'Etc/GMT+12')::date"))
    for day in (today, today + timedelta(days=1)):
        response = await client.put(
            f"/api/v1/nutrition/{day}?dataset=demo&expected_revision=0",
            json=dict(zone=ZONE, energy_intake_kcal=2000, reported_expenditure_kcal=2100),
        )
        assert response.status_code == 200, response.text
    result = await client.get(
        "/api/v1/analytics/daily", params={"start": today, "end": today + timedelta(days=1)}
    )
    assert len(result.json()) == 2
    for row in result.json():
        assert row["nutrition_logging_status"] == "complete"
        assert row["energy_intake_kcal"] == 2000
        assert row["energy_balance_kcal"] is None
    features = await client.get(
        "/api/v1/analytics/forecast-features", params={"start": today, "end": today}
    )
    assert features.json()[0]["balance_kcal"] is None
    db.execute(text("update app.user_profiles set timezone='Pacific/Kiritimati'"))
    result = await client.get("/api/v1/analytics/daily", params={"start": today, "end": today})
    assert result.json()[0]["energy_balance_kcal"] == -100
