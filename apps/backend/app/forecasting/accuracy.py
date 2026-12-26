"""Score one lead time at a time. Never fit models on Personal reads."""

from collections import defaultdict
from datetime import date, datetime, time
from functools import lru_cache
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import numpy as np
from pydantic import BaseModel
from sqlalchemy import Connection, text

from app.forecasting.backtest import Metrics, metrics
from app.forecasting.comparison import compare
from app.forecasting.models import Horizon

Source = Literal["scheduled", "manual"]
Status = Literal["scored", "pending", "awaiting", "missing_target", "insufficient"]


class Observation(BaseModel):
    model: str
    cutoff_at: datetime
    zone: str
    target: date
    predicted_kg: float | None
    actual_kg: float | None
    status: Status
    reason: str | None = None
    lower_kg: float | None = None
    upper_kg: float | None = None
    interval_level: float | None = None
    shared: bool = False


class Coverage(BaseModel):
    level: float
    inside: int
    total: int


class Summary(BaseModel):
    model: str
    available: Metrics
    matched: Metrics
    intervals: list[Coverage]
    history: list[Observation]


def summarize(rows: list[Observation], source: Source) -> list[Summary]:
    groups: dict[str, list[Observation]] = defaultdict(list)
    for row in rows:
        groups[row.model].append(row)
    # Only compare forecasts made together, with the same measured outcome.
    batches = [
        {(r.cutoff_at, r.zone, r.target, r.actual_kg) for r in group if r.status == "scored"}
        for group in groups.values()
    ]
    shared = set.intersection(*batches) if source == "scheduled" and len(batches) > 1 else set()
    summaries = []
    for name, group in groups.items():
        all_errors = []
        matched = []
        intervals: dict[float, list[bool]] = defaultdict(list)
        for row in group:
            if row.status != "scored" or row.actual_kg is None or row.predicted_kg is None:
                continue
            error = row.predicted_kg - row.actual_kg
            all_errors.append(error)
            row.shared = (row.cutoff_at, row.zone, row.target, row.actual_kg) in shared
            if row.shared:
                matched.append(error)
            if (
                row.lower_kg is not None
                and row.upper_kg is not None
                and row.interval_level is not None
            ):
                intervals[row.interval_level].append(row.lower_kg <= row.actual_kg <= row.upper_kg)
        summaries.append(
            Summary(
                model=name,
                available=metrics(all_errors),
                matched=metrics(matched),
                intervals=[
                    Coverage(level=k, inside=sum(v), total=len(v))
                    for k, v in sorted(intervals.items())
                ],
                history=sorted(group, key=lambda r: r.cutoff_at, reverse=True),
            )
        )
    return sorted(summaries, key=lambda s: s.model)


# One row per attempt even when a regression could only fit shorter horizons.
# A later withdrawal (NULL) must supersede an earlier measured value.
ARCHIVE = text("""
    SELECT r.model_version AS model, r.cutoff_at, r.zone,
           COALESCE(p.target_date, (r.cutoff_at AT TIME ZONE r.zone)::date + :days) AS target,
           p.predicted_kg, p.lower_kg, p.upper_kg, p.interval_level, e.actual_kg,
           CASE WHEN p.id IS NULL THEN 'insufficient'
                WHEN p.target_date >= (transaction_timestamp() AT TIME ZONE r.zone)::date THEN 'pending'
                WHEN e.actual_as_of IS NULL THEN 'awaiting'
                WHEN e.actual_kg IS NULL THEN 'missing_target'
                ELSE 'scored' END AS status,
           CASE WHEN p.id IS NULL THEN COALESCE(detail.reason, r.reason) END AS reason
    FROM forecasting.forecast_runs r
    LEFT JOIN forecasting.forecast_points p
      ON p.user_id=r.user_id AND p.run_id=r.id AND p.horizon_days=:days
    LEFT JOIN LATERAL (
        SELECT actual_kg, actual_as_of FROM forecasting.forecast_evaluations
        WHERE user_id=r.user_id AND point_id=p.id AND actual_as_of<=transaction_timestamp()
        ORDER BY actual_as_of DESC LIMIT 1
    ) e ON true
    LEFT JOIN LATERAL (
        SELECT item->>'reason' AS reason
        FROM jsonb_array_elements(r.specification->'preview'->'points') AS item
        WHERE (item->>'horizon_days')::integer=:days LIMIT 1
    ) detail ON p.id IS NULL
    WHERE r.user_id=:owner AND r.mode='live' AND r.specification ? :key
""")


def archived_report(conn: Connection, owner: UUID, days: Horizon, source: Source) -> list[Summary]:
    key = "scheduled_on" if source == "scheduled" else "save_key"
    rows = conn.execute(ARCHIVE, dict(owner=owner, days=days, key=key)).mappings()
    return summarize([Observation.model_validate(row) for row in rows], source)


@lru_cache(maxsize=4)
def demo_report(days: Horizon) -> list[Summary]:
    """Fixed synthetic event-time replay. Only earlier closed errors calibrate bands."""
    replay = compare(days, include_policy=False)
    zone = replay.actual_as_of.zone
    rows: list[Observation] = []
    past: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for trial in replay.trials:
        if trial.model == "naive":
            continue
        row = Observation.model_validate(
            dict(
                model=replay.models[trial.model].version,
                cutoff_at=datetime.combine(trial.origin, time.min, ZoneInfo(zone)),
                zone=zone,
                target=trial.target,
                predicted_kg=trial.predicted_kg,
                actual_kg=trial.actual_kg,
                status=trial.status,
                reason=trial.reason,
            )
        )
        if row.predicted_kg is not None:
            errors = [err for target, err in past[row.model] if target < trial.origin]
            if len(errors) >= 30:
                radius = float(np.quantile(errors, 0.9, method="higher"))
                row.lower_kg = row.predicted_kg - radius
                row.upper_kg = row.predicted_kg + radius
                row.interval_level = 0.9
            if row.actual_kg is not None:
                past[row.model].append((trial.target, abs(row.predicted_kg - row.actual_kg)))
        rows.append(row)
    return summarize(rows, "scheduled")
