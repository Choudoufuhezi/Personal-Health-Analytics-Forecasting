"""One daily batch per owner. All models see the same closed-day snapshot."""

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Connection, text

from app.db import Dataset
from app.forecasting.baselines import ExponentialSmoothing, MovingAverage
from app.forecasting.history import load_snapshot
from app.forecasting.models import ForecastRequest, Ready, Snapshot, WeightModel, run_model
from app.forecasting.persistence import archive, inputs_spec, projected_points, specification
from app.forecasting.preview import preview, regression_model

DAILY_AT = time(8)
BASELINES: tuple[WeightModel, ...] = (MovingAverage(), ExponentialSmoothing())
REGRESSIONS: tuple[Literal["ols", "ridge"], ...] = ("ols", "ridge")


class ScheduleState(BaseModel):
    timezone: str
    hide_weight: bool
    cutoff: datetime
    revision: int
    weight_revision: int

    @property
    def today(self) -> date:
        return self.cutoff.astimezone(ZoneInfo(self.timezone)).date()


def read_state(conn: Connection, owner: UUID) -> ScheduleState:
    row = (
        conn.execute(
            text("""
        SELECT p.timezone, p.hide_weight, transaction_timestamp() AS cutoff,
               coalesce(c.revision, 0) AS revision,
               coalesce(c.weight_revision, 0) AS weight_revision
        FROM app.user_profiles p LEFT JOIN forecasting.changes c USING (user_id)
        WHERE p.user_id=:owner
    """),
            {"owner": owner},
        )
        .mappings()
        .one()
    )
    return ScheduleState.model_validate(row)


class Attempt(BaseModel):
    model_version: str
    status: str
    cutoff_at: datetime
    reason: str | None
    horizons: int


def attempts(conn: Connection, owner: UUID, today: date) -> list[Attempt]:
    rows = conn.execute(
        text("""
        SELECT r.model_version, r.status, r.cutoff_at, r.reason, count(p.id) AS horizons
        FROM forecasting.forecast_runs r
        LEFT JOIN forecasting.forecast_points p ON p.user_id=r.user_id AND p.run_id=r.id
        WHERE r.user_id=:owner AND r.mode='live'
          AND r.specification ? 'scheduled_on' AND r.specification->>'scheduled_on'=:today
        GROUP BY r.id ORDER BY r.model_version
    """),
        {"owner": owner, "today": today.isoformat()},
    )
    return [Attempt.model_validate(row) for row in rows.mappings()]


def daily_request(now: datetime, zone: str) -> ForecastRequest | None:
    if now.astimezone(ZoneInfo(zone)).time() < DAILY_AT:
        return None
    return ForecastRequest(cutoff_at=now, zone=zone, mode="live")


def generate(conn: Connection, owner: UUID, request: ForecastRequest) -> None:
    done = {a.model_version for a in attempts(conn, owner, request.origin)}
    pending = [model for model in BASELINES if model.spec.version not in done]
    regressions = [name for name in REGRESSIONS if regression_model(name).spec.version not in done]
    if not pending and not regressions:
        return
    snapshot = load_snapshot(conn, Dataset.personal, request)
    for model in pending:
        save_baseline(conn, owner, snapshot, model)
    for name in regressions:
        result = preview(snapshot.days, request.origin, name, calibrate=False)
        spec = specification(snapshot, result)
        spec["scheduled_on"] = request.origin.isoformat()
        points = projected_points(result)
        reason = None if points else result.points[0].reason
        archive(conn, owner, snapshot, spec, points, reason)


def save_baseline(conn: Connection, owner: UUID, snapshot: Snapshot, model: WeightModel) -> None:
    run = run_model(model, snapshot)
    spec = inputs_spec(snapshot, run.model)
    spec["scheduled_on"] = run.request.origin.isoformat()
    spec["horizons"] = list(run.request.horizons)
    if isinstance(run.outcome, Ready):
        archive(conn, owner, snapshot, spec, list(run.outcome.points))
    else:
        archive(conn, owner, snapshot, spec, [], run.outcome.reason)
