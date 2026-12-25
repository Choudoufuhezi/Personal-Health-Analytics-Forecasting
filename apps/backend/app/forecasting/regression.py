"""Direct regressions of future measured changes on trailing behaviour."""

from dataclasses import dataclass
from datetime import date
from math import isfinite
from statistics import fmean

import numpy as np

from app.forecasting.models import ForecastDay, Horizon, Insufficient, ModelSpec, Snapshot

MIN_PAIRS = 60
NAMES = (
    "weight_kg",
    "weight_change_7d",
    "intake_ma_7d",
    "expenditure_ma_7d",
    "steps_ma_7d",
    "sleep_ma_7d",
    "active_minutes_ma_7d",
    "logging_completion_rate_7d",
)


@dataclass(frozen=True)
class Predictors:
    baseline_date: date
    values: tuple[float, ...]

    @property
    def kg(self) -> float:
        return self.values[0]


def predictors(days: tuple[ForecastDay, ...], end: int, impute: bool) -> Predictors | None:
    """Index end is the excluded forecast origin. No feature sees the target."""
    if end < 8:
        return None
    week = days[end - 7 : end]
    index = next((i for i in range(end - 1, end - 8, -1) if days[i].weight_kg is not None), None)
    if index is None or index < 7:
        return None
    current = days[index].weight_kg
    previous = days[index - 7].weight_kg
    if current is None or previous is None:
        return None

    means = []
    for key, field in (
        ("intake", "intake_kcal"),
        ("expenditure", "expenditure_kcal"),
        ("steps", "steps"),
        ("sleep", "sleep_hours"),
        ("active_minutes", "active_minutes"),
    ):
        available = [
            getattr(day, field)
            for day in week
            if getattr(day, field) is not None and (impute or key not in dict(day.estimates))
        ]
        if len(available) < 4:
            return None
        means.append(fmean(available))
    completion = sum(d.logging_status == "complete" for d in week) / 7
    return Predictors(days[index].date, (current, current - previous, *means, completion))


@dataclass(frozen=True)
class Sample:
    origin: date
    target: date
    x: Predictors
    change_kg: float


def training(days: tuple[ForecastDay, ...], horizon: Horizon, impute: bool) -> list[Sample]:
    samples = []
    for i in range(8, len(days) - horizon):
        target = days[i + horizon]
        if target.weight_kg is None:
            continue
        x = predictors(days, i, impute)
        if x is not None:
            samples.append(Sample(days[i].date, target.date, x, target.weight_kg - x.kg))
    return samples


@dataclass(frozen=True)
class Fit:
    change_kg: float
    pairs: int
    rank: int
    condition: float | None
    standardized_coefficients: tuple[float, ...]
    residual_rmse_kg: float


def fit(samples: list[Sample], current: Predictors, penalty: float) -> Fit | Insufficient:
    if len(samples) < MIN_PAIRS:
        return Insufficient(
            reason=f"{len(samples)} of {MIN_PAIRS} required measured training pairs."
        )
    x = np.asarray([s.x.values for s in samples], dtype=float)
    y = np.asarray([s.change_kg for s in samples], dtype=float)
    center = x.mean(axis=0)
    spread = x.std(axis=0)
    constant = np.ptp(x, axis=0) == 0
    spread[constant] = 1
    z = (x - center) / spread
    z[:, constant] = 0
    # SVD gives minimum-norm OLS and ridge without inverting a normal matrix.
    u, singular, vt = np.linalg.svd(z, full_matrices=False)
    active = singular > singular[0] * max(z.shape) * np.finfo(float).eps
    gains = np.zeros_like(singular)
    gains[active] = singular[active] / (singular[active] ** 2 + penalty)
    intercept = y.mean()
    beta = vt.T @ (gains * (u.T @ (y - intercept)))
    change = float(intercept + ((np.asarray(current.values) - center) / spread) @ beta)
    residual = y - (intercept + z @ beta)
    if not isfinite(change) or current.kg + change <= 0:
        return Insufficient(reason="Model produced an invalid weight.")
    return Fit(
        change,
        len(samples),
        int(active.sum()),
        float(singular[0] / singular[-1]) if active.all() else None,
        tuple(float(v) for v in beta),
        float(np.sqrt(np.mean(residual**2))),
    )


@dataclass(frozen=True)
class WeightRegression:
    penalty: float = 0.0
    impute: bool = False

    def __post_init__(self) -> None:
        if self.penalty < 0 or not isfinite(self.penalty):
            raise ValueError("Penalty must be finite and nonnegative")

    @property
    def spec(self) -> ModelSpec:
        return ModelSpec(
            version="ridge-v1" if self.penalty else "ols-v1",
            assumptions=("Direct change from the latest measured median, by horizon.",),
            parameters=(
                ("lambda", self.penalty),
                ("minimum_pairs", MIN_PAIRS),
                ("imputation", "policy" if self.impute else "none"),
            ),
        )

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        if self.impute and snapshot.request.imputation != "policy":
            raise ValueError("Imputed regression requires a policy snapshot")
        days = snapshot.days
        x = predictors(days, len(days), self.impute)
        if x is None:
            return Insufficient(
                reason="Need a recent weight, a measurement seven days earlier and four days per weekly signal."
            )
        predictions: dict[Horizon, float] = {}
        for h in snapshot.request.horizons:
            model = fit(training(days, h, self.impute), x, self.penalty)
            if isinstance(model, Insufficient):
                return Insufficient(reason=f"{h} days: {model.reason}")
            predictions[h] = x.kg + model.change_kg
        return predictions
