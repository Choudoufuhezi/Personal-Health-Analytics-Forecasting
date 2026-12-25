"""Synthetic event-time demonstration. Never reads either local database."""

import json
from dataclasses import asdict
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.forecasting.backtest import Backtest, walk_forward
from app.forecasting.baselines import ExponentialSmoothing, MovingAverage
from app.forecasting.history import model_day
from app.forecasting.models import ForecastRequest, Snapshot
from app.imputation import Inputs, build_features
from app.seed import START, ZONE, generate_observations


def demo() -> Backtest:
    weights = {o.day: o.values["weight_kg"] for o in generate_observations() if o.kind == "body"}
    rows = []
    for i in range(365):
        day = START + timedelta(days=i)
        rows.append(Inputs(date=day, weight=weights.get(day)))
    # Each synthetic weight is assumed available by the next local midnight.
    days = tuple(
        model_day(row, (UUID(int=i + 1),) if row.date in weights else ())
        for i, row in enumerate(build_features(rows, "none"))
    )

    def read(request: ForecastRequest) -> Snapshot:
        return Snapshot(request=request, days=days[: (request.origin - START).days])

    end = START + timedelta(days=len(days) - 1)
    cutoff = datetime.combine(end + timedelta(days=1), time.min, ZoneInfo(ZONE))
    truth = read(ForecastRequest(cutoff_at=cutoff, zone=ZONE, mode="backtest"))
    return walk_forward(
        START, end, truth, read, {"moving_average": MovingAverage(), "ses": ExponentialSmoothing()}
    )


if __name__ == "__main__":
    report = demo()
    print(
        json.dumps(
            {
                "availability": "synthetic_event_time",
                "start": report.start.isoformat(),
                "end": report.end.isoformat(),
                "actual_as_of": report.actual_as_of.model_dump(mode="json"),
                "models": {k: v.model_dump(mode="json") for k, v in report.models.items()},
                "scores": [asdict(s) for s in report.scores()],
            },
            indent=2,
            allow_nan=False,
        )
    )
