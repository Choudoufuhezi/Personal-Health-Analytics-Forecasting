from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from app import analytics, main
from app.forecasting.accuracy import Observation, summarize
from app.profiles import local_owner
from app.schema_v1 import evaluations, forecast_runs, points

URL = "/api/v1/analytics/forecast-accuracy"


def test_comparison_requires_same_batch_and_interval_denominator():
    cutoff = datetime(2025, 1, 1, 8, tzinfo=UTC)

    def observation(model, time, predicted):
        return Observation(
            model=model,
            cutoff_at=time,
            target=date(2025, 1, 8),
            zone="UTC",
            predicted_kg=predicted,
            actual_kg=80,
            status="scored",
        )

    first = observation("a", cutoff, 81)
    first.lower_kg, first.upper_kg, first.interval_level = 80, 82, 0.9
    observations = [
        first,
        observation("b", cutoff, 80),
        observation("a", cutoff + timedelta(hours=1), 77),
    ]
    a, b = summarize(observations, "scheduled")
    assert a.available.n == 2 and a.available.mae_kg == 2
    assert a.available.bias_kg == -1 and a.available.rmse_kg == pytest.approx(5**0.5)
    assert a.matched.mae_kg == 1 and b.matched.mae_kg == 0
    assert a.intervals[0].inside == a.intervals[0].total == 1
    assert b.intervals == []
    assert summarize(observations, "manual")[0].matched.n == 0


@pytest.mark.anyio
async def test_synthetic_replay(client):
    response = await client.get(URL, params={"dataset": "demo", "horizon": 7})
    assert response.status_code == 200
    models = response.json()
    assert len(models) == 4
    assert len({m["matched"]["n"] for m in models}) == 1
    assert models[0]["matched"]["n"] > 0
    for m in models:
        rows = m["history"]
        assert len(rows) == 365
        assert m["available"]["n"] == sum(r["status"] == "scored" for r in rows)
        assert m["intervals"][0]["total"] < m["available"]["n"]
        first = next(r for r in reversed(rows) if r["lower_kg"] is not None)
        assert (
            sum(r["status"] == "scored" and r["target"] < first["cutoff_at"][:10] for r in rows)
            >= 30
        )
    for params in ({"horizon": 9}, {"source": "manual"}):
        assert (await client.get(URL, params={"dataset": "demo", **params})).status_code == 422


@pytest.mark.anyio
async def test_owner_history_latest_revision_and_missing_states(client, db, monkeypatch):
    url = URL + "?dataset=personal"
    assert (await client.get(url)).status_code == 401
    monkeypatch.setattr(main, "session_owner", lambda _: "fixture")
    monkeypatch.setattr(analytics, "check_identity", lambda *_: None)
    db.execute(text("update app.user_profiles set hide_weight=false"))
    assert (await client.get(url)).json() == []
    now = db.scalar(text("select transaction_timestamp()"))
    owner = local_owner(db)

    def save(age, spec):
        cutoff = now - timedelta(days=age)
        run = db.scalar(
            forecast_runs.insert()
            .values(
                user_id=owner,
                model_version="ridge-v1",
                cutoff_at=cutoff,
                zone="UTC",
                mode="live",
                status="ready",
                specification=spec,
            )
            .returning(forecast_runs.c.id)
        )
        return db.scalar(
            points.insert()
            .values(
                user_id=owner,
                run_id=run,
                horizon_days=7,
                target_date=cutoff.date() + timedelta(days=7),
                predicted_kg=81,
            )
            .returning(points.c.id)
        )

    for age in (1, 10, 20, 30):
        point = save(age, {"scheduled_on": str((now - timedelta(days=age)).date())})
        if age in (20, 30):
            db.execute(
                evaluations.insert().values(
                    user_id=owner,
                    point_id=point,
                    actual_kg=80,
                    actual_as_of=now - timedelta(hours=2),
                )
            )
        if age == 20:
            db.execute(
                evaluations.insert().values(
                    user_id=owner,
                    point_id=point,
                    actual_kg=None,
                    actual_as_of=now - timedelta(hours=1),
                )
            )
    save(
        2,
        {
            "save_key": "manual",
            "preview": {"points": [{"horizon_days": 14, "reason": "Too few pairs"}]},
        },
    )
    result = (await client.get(url)).json()[0]
    assert result["available"]["n"] == 1 and result["available"]["bias_kg"] == 1
    assert [r["status"] for r in result["history"]] == [
        "pending",
        "awaiting",
        "missing_target",
        "scored",
    ]
    manual = (await client.get(url + "&source=manual&horizon=14")).json()[0]
    assert manual["available"]["mae_kg"] is None
    assert manual["history"][0]["reason"] == "Too few pairs"
    db.execute(text("update app.user_profiles set hide_weight=true"))
    assert (await client.get(url)).status_code == 403
    assert (await client.get(URL + "?dataset=demo")).status_code == 403
