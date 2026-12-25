"""Daily expanding-window evaluation. Only the scorer receives later observations."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import sqrt
from statistics import fmean
from zoneinfo import ZoneInfo

from sqlalchemy import Connection

from app.db import Dataset
from app.forecasting.history import load_snapshot
from app.forecasting.models import (
    ForecastRequest,
    Horizon,
    ModelSpec,
    Snapshot,
    Unavailable,
    WeightModel,
    run_model,
)
from app.forecasting.naive import NaiveForecast


@dataclass(frozen=True)
class Trial:
    origin: date
    target: date
    horizon: Horizon
    model: str
    predicted_kg: float | None
    actual_kg: float | None
    status: str
    reason: str | None = None


@dataclass(frozen=True)
class Metrics:
    n: int
    mae_kg: float | None
    rmse_kg: float | None
    bias_kg: float | None


def metrics(errors: list[float]) -> Metrics:
    if not errors:
        return Metrics(0, None, None, None)
    return Metrics(
        len(errors), fmean(map(abs, errors)), sqrt(fmean(e * e for e in errors)), fmean(errors)
    )


@dataclass(frozen=True)
class Score:
    horizon: Horizon
    model: str
    insufficient: int
    pending: int
    missing_target: int
    available: Metrics
    matched: Metrics
    skill: float | None


@dataclass(frozen=True)
class Backtest:
    start: date
    end: date
    actual_as_of: ForecastRequest
    models: dict[str, ModelSpec]
    trials: list[Trial]

    def scores(self) -> list[Score]:
        scores = []
        for horizon in self.actual_as_of.horizons:
            group = [t for t in self.trials if t.horizon == horizon]
            errors: dict[str, dict[date, float]] = {name: {} for name in self.models}
            for trial in group:
                if trial.predicted_kg is not None and trial.actual_kg is not None:
                    errors[trial.model][trial.origin] = trial.predicted_kg - trial.actual_kg
            # At a fixed horizon the origin uniquely determines the target date.
            shared = set.intersection(*(set(values) for values in errors.values()))
            matched = {
                name: metrics([values[d] for d in sorted(shared)])
                for name, values in errors.items()
            }
            baseline = matched["naive"].mae_kg
            for name, values in errors.items():
                mae = matched[name].mae_kg
                skill = 1 - mae / baseline if mae is not None and baseline else None
                statuses = [t.status for t in group if t.model == name]
                scores.append(
                    Score(
                        horizon,
                        name,
                        statuses.count("insufficient"),
                        statuses.count("pending"),
                        statuses.count("missing_target"),
                        metrics(list(values.values())),
                        matched[name],
                        skill,
                    )
                )
        return scores


def walk_forward(
    start: date,
    end: date,
    actuals: Snapshot,
    history_at: Callable[[ForecastRequest], Snapshot],
    candidates: Mapping[str, WeightModel],
) -> Backtest:
    """Fit at local midnight for each origin, scoring against one frozen later snapshot."""
    spec = actuals.request
    if spec.mode != "backtest" or start > end or end >= spec.origin:
        raise ValueError("Use completed origin dates and a backtest request")
    if "naive" in candidates:
        raise ValueError("The naive benchmark is supplied automatically")
    models: dict[str, WeightModel] = {"naive": NaiveForecast(), **candidates}
    measured = {day.date: day.weight_kg for day in actuals.days}
    trials = []
    zone = ZoneInfo(spec.zone)
    for i in range((end - start).days + 1):
        origin = start + timedelta(days=i)
        request = ForecastRequest(
            cutoff_at=datetime.combine(origin, time.min, zone),
            zone=spec.zone,
            mode="backtest",
            horizons=spec.horizons,
            imputation=spec.imputation,
        )
        snapshot = history_at(request)
        if snapshot.request != request:
            raise ValueError("History must use the requested forecast cutoff and settings")
        for name, model in models.items():
            outcome = run_model(model, snapshot).outcome
            if isinstance(outcome, Unavailable):
                for h in request.horizons:
                    trials.append(
                        Trial(
                            origin,
                            origin + timedelta(days=h),
                            h,
                            name,
                            None,
                            None,
                            "insufficient",
                            outcome.reason,
                        )
                    )
                continue
            for point in outcome.points:
                actual = measured.get(point.target_date)
                status = "scored"
                if point.target_date >= spec.origin:
                    status = "pending"
                elif actual is None:
                    status = "missing_target"
                trials.append(
                    Trial(
                        origin,
                        point.target_date,
                        point.horizon_days,
                        name,
                        point.predicted_kg,
                        actual,
                        status,
                    )
                )
    return Backtest(start, end, spec, {name: m.spec for name, m in models.items()}, trials)


def replay(
    conn: Connection,
    dataset: Dataset,
    start: date,
    end: date,
    actual_as_of: ForecastRequest,
    candidates: Mapping[str, WeightModel],
) -> Backtest:
    """Requery visible revisions at every origin, including corrections and deletions."""

    def read(request: ForecastRequest) -> Snapshot:
        return load_snapshot(conn, dataset, request)

    return walk_forward(start, end, read(actual_as_of), read, candidates)
