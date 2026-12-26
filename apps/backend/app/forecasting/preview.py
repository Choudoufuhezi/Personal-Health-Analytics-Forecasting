"""Read-only weight projections over completed daily snapshots."""

from datetime import date, timedelta
from typing import Literal

import numpy as np
from pydantic import BaseModel

from app.forecasting.models import ForecastDay, Horizon, Insufficient
from app.forecasting.regression import (
    MIN_PAIRS,
    NAMES,
    Sample,
    WeightRegression,
    fit,
    predictors,
    training,
)

HORIZONS: tuple[Horizon, ...] = (7, 14, 30, 90)


class Projection(BaseModel):
    horizon_days: Horizon
    target_date: date
    pairs: int
    missing_pairs: int
    predicted_kg: float | None = None
    change_kg: float | None = None
    reason: str | None = None
    calibration_count: int = 0
    radius_kg: float | None = None
    rank: int | None = None
    condition: float | None = None
    residual_rmse_kg: float | None = None
    coefficients: dict[str, float] | None = None


class Preview(BaseModel):
    origin: date
    baseline_date: date | None
    baseline_kg: float | None
    model: Literal["ols", "ridge"]
    penalty: float
    points: list[Projection]
    save_key: str | None = None


def calibration_errors(samples: list[Sample], penalty: float) -> list[float]:
    """Score only past forecasts whose target is already known at preview time."""
    errors = []
    count = 0
    for sample in samples:
        while count < len(samples) and samples[count].target < sample.origin:
            count += 1
        if count < MIN_PAIRS:
            continue
        result = fit(samples[:count], sample.x, penalty)
        if not isinstance(result, Insufficient):
            errors.append(abs(sample.change_kg - result.change_kg))
    return errors


def regression_model(name: Literal["ols", "ridge"]) -> WeightRegression:
    return WeightRegression(penalty=1.0 if name == "ridge" else 0.0)


def preview(
    days: tuple[ForecastDay, ...],
    origin: date,
    model: Literal["ols", "ridge"],
    *,
    calibrate: bool = True,
) -> Preview:
    if days and days[-1].date != origin - timedelta(days=1):
        raise ValueError("Preview requires history through the prior day")
    baseline = next((d for d in reversed(days[-7:]) if d.weight_kg is not None), None)
    x = predictors(days, len(days), False)
    penalty = regression_model(model).penalty
    points = []
    for h in HORIZONS:
        samples = training(days, h, False)
        point = Projection(
            horizon_days=h,
            target_date=origin + timedelta(days=h),
            pairs=len(samples),
            missing_pairs=max(0, MIN_PAIRS - len(samples)),
        )
        points.append(point)
        if x is None:
            point.reason = (
                "No measured weight in the last seven completed days."
                if baseline is None
                else "Need a reading seven days before baseline and four days per weekly signal."
            )
            continue
        result = fit(samples, x, penalty)
        if isinstance(result, Insufficient):
            point.reason = result.reason
            continue
        point.change_kg = result.change_kg
        point.predicted_kg = x.kg + result.change_kg
        point.rank = result.rank
        point.condition = result.condition
        point.residual_rmse_kg = result.residual_rmse_kg
        point.coefficients = dict(zip(NAMES, result.standardized_coefficients, strict=True))
        if not calibrate:
            continue
        errors = calibration_errors(samples, penalty)
        point.calibration_count = len(errors)
        if len(errors) >= 30:
            point.radius_kg = float(np.quantile(errors, 0.9, method="higher"))
    return Preview(
        origin=origin,
        baseline_date=baseline.date if baseline else None,
        baseline_kg=baseline.weight_kg if baseline else None,
        model=model,
        penalty=penalty,
        points=points,
    )
