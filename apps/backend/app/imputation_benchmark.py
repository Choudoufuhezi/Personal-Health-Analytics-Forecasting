"""Reproducible masking experiment on the synthetic 2025 calendar only."""

import csv
import sys
from random import Random
from statistics import fmean, linear_regression
from typing import get_args

from sqlalchemy import text

from app.db import Dataset, check_identity, engine
from app.imputation import FILLABLE, Features, Inputs, Strategy, build_features
from app.profiles import local_owner


def mask(rows: list[Inputs], key: str, pattern: str, rate: float) -> set[int]:
    eligible = [i for i, row in enumerate(rows) if getattr(row, key) is not None]
    count = round(len(eligible) * rate)
    rng = Random(22)
    if pattern == "weekend":
        eligible = [i for i in eligible if rows[i].date.weekday() >= 5]
        return set(rng.sample(eligible, min(count, len(eligible))))
    if pattern == "random":
        return set(rng.sample(eligible, count))
    # Randomly remove blocks of three consecutive calendar days.
    available = set(eligible)
    rng.shuffle(eligible)
    hidden: set[int] = set()
    for i in eligible:
        for j in range(i, i + 3):
            if j in available:
                hidden.add(j)
            if len(hidden) == count:
                return hidden
    return hidden


def forecast_mae(rows: list[Features], key: str) -> tuple[int, float | None]:
    """Expanding-window diagnostic only. Fit next-day weight change on one feature."""
    xs: list[float] = []
    ys: list[float] = []
    errors = []
    for today, tomorrow in zip(rows, rows[1:], strict=False):
        weight = today.signals["weight"].observed
        actual = tomorrow.signals["weight"].observed
        if weight is None or actual is None:
            continue
        x = today.signals[key].value
        # All strategies score identical measured pairs, with persistence as fallback.
        delta = 0.0
        if x is not None and len(xs) >= 30 and min(xs) != max(xs):
            slope, intercept = linear_regression(xs, ys)
            delta = slope * x + intercept
        errors.append(abs(weight + delta - actual))
        if x is not None:
            xs.append(x)
            ys.append(actual - weight)
    return len(errors), fmean(errors) if errors else None


def experiment(rows: list[Inputs]):
    for key in FILLABLE:
        for pattern in ("random", "block", "weekend"):
            for rate in (0.1, 0.2, 0.3):
                hidden = mask(rows, key, pattern, rate)
                masked = [
                    r.model_copy(update={key: None}) if i in hidden else r
                    for i, r in enumerate(rows)
                ]
                for strategy in get_args(Strategy):
                    features = build_features(masked, strategy)
                    errors = []
                    for i in sorted(hidden):
                        signal = features[i].signals[key]
                        if signal.value is not None:
                            errors.append(signal.value - getattr(rows[i], key))
                    yield (
                        key,
                        pattern,
                        rate,
                        strategy,
                        len(hidden),
                        len(errors),
                        fmean(map(abs, errors)) if errors else None,
                        fmean(e * e for e in errors) ** 0.5 if errors else None,
                        fmean(errors) if errors else None,
                        *forecast_mae(features, key),
                    )


if __name__ == "__main__":
    with engine(Dataset.demo).connect() as conn:
        check_identity(conn, Dataset.demo)
        data = conn.execute(
            text("""
            select * from analytics.mart_forecast_inputs where user_id=:owner
            and date between '2025-01-01' and '2025-12-31' order by date
        """),
            {"owner": local_owner(conn)},
        ).mappings()
        rows = [Inputs.model_validate(r) for r in data]
    writer = csv.writer(sys.stdout)
    writer.writerow(
        (
            "metric",
            "pattern",
            "requested_rate",
            "strategy",
            "hidden",
            "filled",
            "mae",
            "rmse",
            "bias",
            "measured_pairs",
            "forecast_mae_kg",
        )
    )
    writer.writerows(experiment(rows))
