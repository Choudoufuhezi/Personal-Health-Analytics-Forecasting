from datetime import UTC, date, datetime, timedelta
from math import sqrt
from uuid import UUID

import pytest
from sqlalchemy import text

from app.db import Dataset
from app.forecasting.backtest import metrics, replay, walk_forward
from app.forecasting.baselines import ExponentialSmoothing, MovingAverage
from app.forecasting.demo import demo
from app.forecasting.history import model_day
from app.forecasting.models import ForecastRequest, Insufficient, Snapshot
from app.imputation import Inputs, build_features

START = date(2026, 3, 1)


def calendar(weights):
    inputs = [Inputs(date=START + timedelta(days=i), weight=w) for i, w in enumerate(weights)]
    days = tuple(
        model_day(f, (UUID(int=i + 1),) if weights[i] is not None else ())
        for i, f in enumerate(build_features(inputs))
    )
    cutoff = datetime(2026, 3, 1, 8, tzinfo=UTC) + timedelta(days=len(days))
    request = ForecastRequest(
        cutoff_at=cutoff, zone="America/Vancouver", mode="backtest", horizons=(7,)
    )
    return Snapshot(request=request, days=days)


def experiment(weights, start=7, end=10):
    truth = calendar(weights)
    origins = []

    def read(request):
        origins.append(request.cutoff_at.astimezone(UTC))
        return Snapshot(request=request, days=truth.days[: (request.origin - START).days])

    result = walk_forward(
        START + timedelta(days=start),
        START + timedelta(days=end),
        truth,
        read,
        {"ma": MovingAverage()},
    )
    return result, origins


def test_average_uses_exact_window():
    model = MovingAverage()
    assert model.predict(calendar([100, 71, 72, 73, 74, 75, 76, 77])) == {7: 74}
    assert isinstance(model.predict(calendar([80] * 7 + [None])), Insufficient)
    assert isinstance(model.predict(calendar([80] * 6)), Insufficient)


@pytest.mark.parametrize("alpha", [0, -0.1, 1.01, float("nan")])
def test_invalid_alpha(alpha):
    with pytest.raises(ValueError):
        ExponentialSmoothing(alpha)


def test_smoothing_counts_measured_days_and_skips_gaps():
    model = ExponentialSmoothing(0.5)
    assert isinstance(model.predict(calendar([80] * 13 + [None])), Insufficient)
    assert model.predict(calendar([80] * 12 + [84, None, 86, None])) == {7: 84}
    assert ExponentialSmoothing(1).predict(calendar([80] * 13 + [83])) == {7: 83}
    assert isinstance(model.predict(calendar([80] * 14 + [None] * 7)), Insufficient)


def test_metrics_and_signed_error():
    m = metrics([-1, 3])
    assert (m.n, m.mae_kg, m.rmse_kg, m.bias_kg) == (2, 2, sqrt(5), 1)
    assert metrics([]).mae_kg is None


def test_matched_origins_missing_actual_pending_and_dst():
    weights = [70] * 6 + [77, None, 80, 80, 80, 80, 80, 80, 71, None, 79]
    report, origins = experiment(weights)
    assert origins[1] - origins[0] == timedelta(hours=23)
    naive, ma = report.scores()
    assert (naive.available.n, naive.missing_target, naive.pending) == (2, 1, 1)
    assert naive.matched.n == ma.matched.n == 1
    assert naive.available.mae_kg == 3.5
    assert naive.matched.bias_kg == 6
    assert ma.matched.mae_kg == 0 and ma.skill == 1
    assert ma.insufficient == 3 and naive.skill == 0
    assert all(t.reason for t in report.trials if t.status == "insufficient")


def test_future_target_does_not_change_predictions():
    original, _ = experiment([80] * 18)
    changed, _ = experiment([80] * 14 + [90] * 4)
    assert [t.predicted_kg for t in original.trials] == [t.predicted_kg for t in changed.trials]
    assert all(s.skill is None for s in original.scores())
    assert all(s.matched.bias_kg == -10 for s in changed.scores())


def test_no_overlap_and_bad_snapshots():
    report, _ = experiment([80] * 6 + [None] + [80] * 11, start=7, end=7)
    assert all(s.matched.n == 0 and s.skill is None for s in report.scores())
    truth = calendar([80] * 18)
    with pytest.raises(ValueError, match="cutoff"):
        walk_forward(START, START, truth, lambda request: truth, {})


def test_full_demo_denominators():
    report = demo()
    assert len(report.trials) == 365 * 4 * 3
    for score in report.scores():
        assert score.pending + score.missing_target + score.insufficient + score.available.n == 365
        assert 0 < score.matched.n <= score.available.n


def test_replay_before_demo_ingestion_has_no_forecasts(db):
    spec = ForecastRequest(
        cutoff_at=db.scalar(text("select transaction_timestamp()")),
        zone="UTC",
        mode="backtest",
        horizons=(7,),
    )
    report = replay(db, Dataset.demo, date(2025, 1, 1), date(2025, 1, 2), spec, {})
    assert report.scores()[0].insufficient == 2
