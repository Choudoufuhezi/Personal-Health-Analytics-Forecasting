from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.db import Dataset
from app.forecasting.history import load_snapshot, revision_cutoff
from app.forecasting.models import (
    ForecastRequest,
    Horizon,
    Insufficient,
    ModelSpec,
    Ready,
    Snapshot,
    Unavailable,
    run_model,
)


def request(**changes):
    data = dict(
        cutoff_at=datetime(2026, 3, 9, 5, tzinfo=UTC), zone="America/Vancouver", mode="backtest"
    )
    return ForecastRequest(**(data | changes))


class FixtureModel:
    spec = ModelSpec(version="fixture-v1", assumptions=("Synthetic output",))

    def __init__(self, output):
        self.output = output

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        return self.output


def test_local_horizons_and_order():
    snapshot = Snapshot(request=request(), days=())
    result = run_model(FixtureModel({90: 81, 7: 80, 30: 82, 14: 80.5}), snapshot)
    assert result.request.origin == date(2026, 3, 8)
    assert isinstance(result.outcome, Ready)
    assert [p.horizon_days for p in result.outcome.points] == [7, 14, 30, 90]
    assert result.outcome.points[0].target_date == date(2026, 3, 15)
    assert result.outcome.points[1].predicted_kg == 80.5
    assert type(result).model_validate_json(result.model_dump_json()) == result


def test_unavailable_has_no_points():
    result = run_model(
        FixtureModel(Insufficient(reason="Missing weight")), Snapshot(request=request(), days=())
    )
    assert isinstance(result.outcome, Unavailable)
    assert result.outcome.reason == "Missing weight"
    assert "points" not in result.outcome.model_dump()


@pytest.mark.parametrize(
    "changes",
    [
        {"cutoff_at": datetime(2025, 1, 1)},
        {"zone": "Unknown/Zone"},
        {"horizons": []},
        {"horizons": [7, 7]},
        {"horizons": [1]},
        {"imputation": "retrospective"},
    ],
)
def test_invalid_requests(changes):
    with pytest.raises(ValidationError):
        request(**changes)


@pytest.mark.parametrize(
    "output", [{}, {7: 80, 14: 81}, {7: 0}, {7: -1}, {7: float("nan")}, {7: float("inf")}]
)
def test_invalid_predictions(output):
    with pytest.raises(ValueError):
        run_model(FixtureModel(output), Snapshot(request=request(horizons=(7,)), days=()))


@pytest.mark.anyio
async def test_snapshot_rebuckets_only_visible_measurements(client, db):
    cutoff = db.scalar(text("select transaction_timestamp()"))
    spec = request(cutoff_at=cutoff)
    # 02:00 UTC on the origin date is the previous evening in Vancouver.
    instant = f"{spec.origin}T02:00:00Z"
    measured = []
    for kg, method in [(78, "measured"), (80, "measured"), (99, "estimated")]:
        response = await client.post(
            "/api/v1/body-measurements?dataset=demo",
            json={
                "measured_at": instant,
                "zone": "UTC",
                "weight_kg": kg,
                "methods": {"weight_kg": method},
            },
        )
        assert response.status_code == 201
        if method == "measured":
            measured.append(response.json()["id"])
    result = load_snapshot(db, Dataset.demo, spec)
    last = result.days[-1]
    assert last.date == spec.origin - timedelta(days=1)
    assert last.weight_kg == 79
    assert {str(i) for i in last.weight_record_ids} == set(measured)
    assert not any(day.estimates for day in result.days)
    with pytest.raises(ValidationError):
        Snapshot(request=spec, days=result.days[:-1])
    earlier = load_snapshot(db, Dataset.demo, request(cutoff_at=cutoff - timedelta(seconds=1)))
    assert all(day.date != last.date or day.weight_kg is None for day in earlier.days)
    with pytest.raises(ValueError, match="future"):
        load_snapshot(db, Dataset.demo, request(cutoff_at=cutoff + timedelta(days=1)))


def test_cutoff_restored_even_on_failure(db):
    cutoff = datetime(2025, 1, 1, tzinfo=UTC)
    with revision_cutoff(db, cutoff):
        with pytest.raises(RuntimeError), revision_cutoff(db, cutoff + timedelta(days=1)):
            raise RuntimeError("cancel")
        assert (
            db.scalar(text("select current_setting('trajectory.cutoff_at')::timestamptz")) == cutoff
        )


@pytest.mark.anyio
async def test_preserves_trailing_gaps_and_excludes_origin(client, db):
    spec = request(cutoff_at=db.scalar(text("select transaction_timestamp()")), zone="UTC")
    for days_ago, weight in [(4, 75), (0, 82)]:
        day = spec.origin - timedelta(days=days_ago)
        result = await client.post(
            "/api/v1/body-measurements?dataset=demo",
            json={
                "measured_at": f"{day}T00:00:00Z",
                "zone": "UTC",
                "weight_kg": weight,
                "methods": {"weight_kg": "measured"},
            },
        )
        assert result.status_code == 201
        snapshot = load_snapshot(db, Dataset.demo, spec)
        assert [d.weight_kg for d in snapshot.days[-4:]] == [75, None, None, None]
        assert snapshot.days[-1].date == spec.origin - timedelta(days=1)
        assert snapshot.days[-1].weight_record_ids == ()
