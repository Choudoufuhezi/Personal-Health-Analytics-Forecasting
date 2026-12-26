from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import analytics, main
from app.forecasting import schedule, scheduler
from app.forecasting.evaluate import evaluate
from app.forecasting.models import ForecastRequest, Snapshot
from app.forecasting.schedule import attempts, daily_request, generate
from app.profiles import local_owner


@pytest.mark.parametrize("month,hour", [(1, 13), (7, 12)])
def test_local_eight_and_same_day_catchup(month, hour):
    zone = "America/New_York"
    due = datetime(2026, month, 10, hour, tzinfo=UTC)
    assert daily_request(due - timedelta(seconds=1), zone) is None
    assert daily_request(due, zone).origin == due.date()
    late = due + timedelta(days=3, hours=5)
    request = daily_request(late, zone)
    assert request.origin == late.date() and request.cutoff_at == late
    assert daily_request(due, "America/Los_Angeles") is None


@pytest.mark.anyio
async def test_scheduled_attempts_and_change_signal(client, db, monkeypatch):
    path = "/api/v1/analytics/forecast-status?dataset=personal"
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path.replace("personal", "demo"))).status_code == 422
    monkeypatch.setattr(main, "session_owner", lambda request: "fixture")
    monkeypatch.setattr(analytics, "check_identity", lambda *_: None)
    monkeypatch.setattr(scheduler, "check_identity", lambda *_: None)
    db.execute(text("UPDATE app.user_profiles SET timezone='UTC', hide_weight=false"))
    before = (await client.get(path)).json()
    now = db.scalar(text("select transaction_timestamp()"))
    request = ForecastRequest(cutoff_at=now, zone="UTC", mode="live")
    owner = local_owner(db)
    reads = []

    def empty(conn, dataset, request):
        reads.append(request)
        return Snapshot(request=request, days=())

    monkeypatch.setattr(schedule, "load_snapshot", empty)
    generate(db, owner, request)
    generate(db, owner, request)
    assert reads == [request]
    after = (await client.get(path)).json()
    assert before["revision"] == after["revision"]
    assert len(after["attempts"]) == 4
    assert all(
        a["status"] == "insufficient" and a["reason"] and a["horizons"] == 0
        for a in after["attempts"]
    )
    db.execute(text("UPDATE app.user_profiles SET hide_weight=true"))
    assert scheduler.process(db, None) is None
    hidden = (await client.get(path)).json()
    assert hidden["attempts"] == [] and hidden["revision"] > before["revision"]


@pytest.mark.anyio
async def test_observed_baselines_use_completed_days(client, db, monkeypatch):
    from app.db import Dataset
    from app.forecasting.history import load_snapshot

    now = db.scalar(text("select transaction_timestamp()"))
    request = ForecastRequest(cutoff_at=now, zone="UTC", mode="live")
    owner = local_owner(db)
    for offset in range(15):
        day = request.origin - timedelta(days=offset)
        response = await client.post(
            "/api/v1/body-measurements?dataset=demo",
            json={
                "measured_at": f"{day}T00:00:00Z",
                "zone": "UTC",
                "weight_kg": 95 if offset == 0 else 80,
                "methods": {"weight_kg": "measured"},
            },
        )
        assert response.status_code == 201
    snapshot = load_snapshot(db, Dataset.demo, request)
    # Isolate these synthetic readings from existing Demo training history.
    snapshot = Snapshot(request=request, days=snapshot.days[-14:])
    monkeypatch.setattr(schedule, "load_snapshot", lambda *_: snapshot)
    generate(db, owner, request)
    rows = attempts(db, owner, request.origin)
    assert sorted(r.horizons for r in rows) == [0, 0, 4, 4]
    assert set(db.scalars(text("select predicted_kg from forecasting.forecast_points"))) == {80}


@pytest.mark.anyio
async def test_evaluation_catches_late_data_in_original_zone(client, db):
    owner = local_owner(db)
    now = db.scalar(text("select transaction_timestamp()"))
    day = datetime(2024, 12, 20, tzinfo=UTC)
    run = db.scalar(
        text("""
        INSERT INTO forecasting.forecast_runs
          (user_id, model_version, cutoff_at, zone, mode, status, specification)
        VALUES (:owner, 'test', :cutoff, 'America/Vancouver', 'live', 'ready', '{}')
        RETURNING id
    """),
        {"owner": owner, "cutoff": day - timedelta(days=7) + timedelta(hours=16)},
    )
    db.execute(
        text("""
        INSERT INTO forecasting.forecast_points
          (user_id,run_id,horizon_days,target_date,predicted_kg)
        VALUES (:owner,:run,7,:target,81)
    """),
        {"owner": owner, "run": run, "target": day.date()},
    )
    actuals = text("select actual_kg from forecasting.forecast_evaluations order by actual_as_of")
    evaluate(db, owner, day + timedelta(hours=26), recheck=True)
    assert db.scalars(actuals).all() == []
    evaluate(db, owner, day + timedelta(hours=32), recheck=False)
    assert db.scalars(actuals).all() == [None]
    before = db.scalar(text("SELECT weight_revision FROM forecasting.changes"))
    for kg, method in [(78, "measured"), (82, "measured"), (99, "estimated")]:
        response = await client.post(
            "/api/v1/body-measurements?dataset=demo",
            json={
                "measured_at": "2024-12-21T02:00:00Z",
                "zone": "UTC",
                "weight_kg": kg,
                "methods": {"weight_kg": method},
            },
        )
        assert response.status_code == 201
    assert db.scalar(text("SELECT weight_revision FROM forecasting.changes")) > before
    evaluate(db, owner, now, recheck=False)
    assert db.scalars(actuals).all() == [None]
    evaluate(db, owner, now, recheck=True)
    evaluate(db, owner, now, recheck=True)
    assert db.scalars(actuals).all() == [None, 80]
