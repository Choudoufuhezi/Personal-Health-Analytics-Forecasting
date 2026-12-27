"""Pin the distinct preview, strict model and daily archive contracts."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from app.forecasting import schedule
from app.forecasting.backtest import walk_forward
from app.forecasting.models import (
    ForecastDay,
    ForecastRequest,
    Ready,
    Snapshot,
    Unavailable,
    run_model,
)
from app.forecasting.preview import preview, regression_model
from app.profiles import local_owner

CUTOFF = datetime(2025, 5, 1, 8, tzinfo=UTC)
TARGETS = [date(2025, 5, 8), date(2025, 5, 15), date(2025, 5, 31), date(2025, 7, 30)]


@pytest.fixture
def complete_history(db):
    # Borrow only Demo identifiers to satisfy the archive foreign keys.
    ids = db.scalars(
        text("select record_id from app.body_measurements order by record_id limit 100")
    )
    request = ForecastRequest(cutoff_at=CUTOFF, zone="UTC", mode="live")
    days = tuple(
        ForecastDay(
            date=request.origin - timedelta(days=100 - i),
            weight_kg=75,
            weight_record_ids=(record_id,),
            intake_kcal=2000,
            expenditure_kcal=2200,
            steps=5000,
            active_minutes=40,
            sleep_hours=7,
            logging_status="complete",
            estimates=(),
        )
        for i, record_id in enumerate(ids)
    )
    assert len(days) == 100
    return Snapshot(request=request, days=days)


def test_partial_preview_and_strict_model_share_the_same_history(complete_history):
    snapshot = complete_history
    request = snapshot.request
    result = preview(snapshot.days, request.origin, "ridge", calibrate=False)
    assert result.baseline_date == date(2025, 4, 30)
    assert result.baseline_kg == 75
    assert [p.horizon_days for p in result.points] == [7, 14, 30, 90]
    assert [p.target_date for p in result.points] == TARGETS
    assert [p.pairs for p in result.points] == [85, 78, 62, 2]
    assert [p.missing_pairs for p in result.points] == [0, 0, 0, 58]
    assert [p.predicted_kg for p in result.points] == [75, 75, 75, None]
    assert [p.change_kg for p in result.points] == [0, 0, 0, None]
    reason = "2 of 60 required measured training pairs."
    assert [p.reason for p in result.points] == [None, None, None, reason]

    model = regression_model("ridge")
    strict = run_model(model, snapshot)
    assert strict.request.cutoff_at == CUTOFF
    assert strict.model.version == "ridge-v1"
    assert isinstance(strict.outcome, Unavailable)
    assert strict.outcome.reason == f"90 days: {reason}"

    single = request.model_copy(update={"horizons": (7,)})
    outcome = run_model(model, Snapshot(request=single, days=snapshot.days)).outcome
    assert isinstance(outcome, Ready)
    (point,) = outcome.points
    assert point.target_date == TARGETS[0] and point.predicted_kg == 75


def test_walk_forward_counts_an_unavailable_request_once_per_horizon(complete_history):
    origin = complete_history.request.origin
    actuals = Snapshot(
        request=ForecastRequest(
            cutoff_at=datetime(2025, 8, 1, tzinfo=UTC), zone="UTC", mode="backtest"
        ),
        days=(),
    )

    def history_at(request):
        assert request.cutoff_at == datetime(2025, 5, 1, tzinfo=UTC)
        return Snapshot(request=request, days=complete_history.days)

    report = walk_forward(origin, origin, actuals, history_at, {"ridge": regression_model("ridge")})
    trials = [t for t in report.trials if t.model == "ridge"]
    assert [t.target for t in trials] == TARGETS
    assert all(t.status == "insufficient" and t.predicted_kg is None for t in trials)
    scores = [s for s in report.scores() if s.model == "ridge"]
    assert [s.insufficient for s in scores] == [1, 1, 1, 1]
    assert all(s.available.n == 0 and s.available.mae_kg is None for s in scores)


def test_daily_archive_keeps_only_available_ridge_points_on_retry(
    db, monkeypatch, complete_history
):
    owner = local_owner(db)

    def load(conn, dataset, request):
        assert request == complete_history.request
        return complete_history

    monkeypatch.setattr(schedule, "load_snapshot", load)
    for _ in range(2):
        schedule.generate(db, owner, complete_history.request)

    run = db.execute(
        text("""
        select id, status, cutoff_at, specification from forecasting.forecast_runs
        where user_id = :owner and model_version = 'ridge-v1'
          and specification->>'scheduled_on' = '2025-05-01'
        """),
        {"owner": owner},
    ).one()
    assert run.status == "ready" and run.cutoff_at == CUTOFF
    assert run.specification["days"] == [d.model_dump(mode="json") for d in complete_history.days]
    ids = db.scalars(
        text("select record_id from forecasting.forecast_inputs where run_id=:run"),
        {"run": run.id},
    )
    assert set(ids) == {d.weight_record_ids[0] for d in complete_history.days}
    points = db.execute(
        text("""
        select horizon_days, target_date, predicted_kg from forecasting.forecast_points
        where run_id=:run order by horizon_days
        """),
        {"run": run.id},
    ).all()
    assert points == [(7, TARGETS[0], 75), (14, TARGETS[1], 75), (30, TARGETS[2], 75)]
