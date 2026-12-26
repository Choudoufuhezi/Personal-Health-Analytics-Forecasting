"""Run seven benchmarks on identical event-time origins, separately by horizon."""

import json
from dataclasses import asdict
from datetime import datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.forecasting.backtest import Backtest, walk_forward
from app.forecasting.baselines import ExponentialSmoothing, MovingAverage
from app.forecasting.history import model_day
from app.forecasting.models import ForecastRequest, Horizon, Snapshot, WeightModel
from app.forecasting.preview import HORIZONS
from app.forecasting.regression import WeightRegression
from app.imputation import Inputs, build_features
from app.seed import START, ZONE, generate_nutrition, generate_observations


def demo_inputs() -> list[Inputs]:
    rows = [Inputs(date=START + timedelta(days=i)) for i in range(365)]
    for kind, day, v in generate_observations():
        row = rows[(day - START).days]
        if kind == "body":
            row.weight = v["weight_kg"]
        elif kind == "activity":
            row.steps = v["steps"]
            row.active_minutes = v["active_seconds"] / 60
            row.expenditure = v["energy_kcal"]
        elif kind == "sleep":
            row.sleep = v["asleep_seconds"] / 3600
    for _, day, v in generate_nutrition():
        row = rows[(day - START).days]
        row.intake = v["energy_intake_kcal"]
        row.nutrition_logging_status = "complete"
    return rows


def compare(horizon: Horizon, *, include_policy: bool = True) -> Backtest:
    policy: Literal["policy", "none"] = "policy" if include_policy else "none"
    days = tuple(
        model_day(row, (UUID(int=i + 1),) if row.signals["weight"].observed is not None else ())
        for i, row in enumerate(build_features(demo_inputs(), policy))
    )

    def read(request: ForecastRequest) -> Snapshot:
        return Snapshot(request=request, days=days[: (request.origin - START).days])

    end = days[-1].date
    cutoff = datetime.combine(end + timedelta(days=1), time.min, ZoneInfo(ZONE))
    truth = read(
        ForecastRequest(
            cutoff_at=cutoff, zone=ZONE, mode="backtest", horizons=(horizon,), imputation=policy
        )
    )
    candidates: dict[str, WeightModel] = {
        "moving_average": MovingAverage(),
        "ses": ExponentialSmoothing(),
        "ols": WeightRegression(),
        "ridge": WeightRegression(1),
    }
    if include_policy:
        candidates.update(
            ols_policy=WeightRegression(impute=True), ridge_policy=WeightRegression(1, True)
        )
    return walk_forward(START, end, truth, read, candidates)


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "availability": "synthetic_event_time",
                "scores": [asdict(score) for h in HORIZONS for score in compare(h).scores()],
            },
            allow_nan=False,
        )
    )
