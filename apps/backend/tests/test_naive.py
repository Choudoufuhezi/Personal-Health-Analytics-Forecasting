from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text

from app.db import Dataset
from app.forecasting.history import load_snapshot, model_day
from app.forecasting.models import ForecastRequest, Ready, Snapshot, Unavailable, run_model
from app.forecasting.naive import NaiveForecast
from app.imputation import Inputs, build_features
from app.seed import ZONE, generate_observations


def snapshot(weights: list[float | None], **changes) -> Snapshot:
    spec = ForecastRequest(
        cutoff_at=datetime(2026, 1, 1, 8, tzinfo=UTC), zone=ZONE, mode="backtest", **changes
    )
    start = spec.origin - timedelta(days=len(weights))
    rows = [Inputs(date=start + timedelta(days=i), weight=w) for i, w in enumerate(weights)]
    days = tuple(
        model_day(row, (UUID(int=i + 1),) if weights[i] is not None else ())
        for i, row in enumerate(build_features(rows))
    )
    return Snapshot(request=spec, days=days)


@pytest.mark.parametrize("weights", [[], [None], [None] * 10])
def test_missing_measurement(weights):
    outcome = run_model(NaiveForecast(), snapshot(weights)).outcome
    assert isinstance(outcome, Unavailable)
    assert "No measured weight" in outcome.reason


def test_seventh_day_is_eligible_even_with_gaps():
    history = snapshot([89.5, 80.125] + [None] * 6, horizons=(90, 14), imputation="policy")
    run = run_model(NaiveForecast(), history)
    assert run.model.version == "naive-v1"
    assert isinstance(run.outcome, Ready)
    assert [(p.horizon_days, p.predicted_kg) for p in run.outcome.points] == [
        (90, 80.125),
        (14, 80.125),
    ]


def test_day_eight_is_stale():
    outcome = run_model(NaiveForecast(), snapshot([80] + [None] * 7)).outcome
    assert isinstance(outcome, Unavailable)
    assert "8 days old" in outcome.reason


def test_demo_event_time_baseline():
    # Simulate same-day availability without changing database ingestion timestamps.
    weights = {o.day: o.values["weight_kg"] for o in generate_observations() if o.kind == "body"}
    calendar = [weights.get(min(weights) + timedelta(days=i)) for i in range(365)]
    result = run_model(NaiveForecast(), snapshot(calendar))
    assert isinstance(result.outcome, Ready)
    assert [p.predicted_kg for p in result.outcome.points] == [weights[max(weights)]] * 4
    assert [p.target_date.isoformat() for p in result.outcome.points] == [
        "2026-01-08",
        "2026-01-15",
        "2026-01-31",
        "2026-04-01",
    ]


@pytest.mark.anyio
async def test_demo_loader_uses_only_measured_medians(client, db):
    spec = ForecastRequest(
        cutoff_at=db.scalar(text("select transaction_timestamp()")), zone="UTC", mode="backtest"
    )
    for age, kg, method in [(1, 110, "estimated"), (2, 80, "measured"), (2, 84, "measured")]:
        day = spec.origin - timedelta(days=age)
        response = await client.post(
            "/api/v1/body-measurements?dataset=demo",
            json={
                "measured_at": f"{day}T00:00:00Z",
                "zone": "UTC",
                "weight_kg": kg,
                "methods": {"weight_kg": method},
            },
        )
        assert response.status_code == 201
        if method == "estimated":
            assert isinstance(
                run_model(NaiveForecast(), load_snapshot(db, Dataset.demo, spec)).outcome,
                Unavailable,
            )
    run = run_model(NaiveForecast(), load_snapshot(db, Dataset.demo, spec))
    assert isinstance(run.outcome, Ready)
    assert [p.predicted_kg for p in run.outcome.points] == [82] * 4
