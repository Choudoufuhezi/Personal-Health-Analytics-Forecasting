"""Archive immutable live forecasts and the observed daily inputs behind them."""

import hashlib
import json
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Connection, select
from sqlalchemy.dialects.postgresql import insert

from app.forecasting.models import ModelSpec, Point, Snapshot
from app.forecasting.preview import Preview
from app.forecasting.regression import WeightRegression
from app.schema_v1 import forecast_runs as runs
from app.schema_v1 import inputs, points


class SavedForecast(BaseModel):
    id: UUID
    cutoff_at: datetime
    zone: str
    model_version: str
    preview: Preview


def specification(snapshot: Snapshot, result: Preview) -> dict:
    """Exclude transaction time so retries can return the first saved cutoff."""
    if snapshot.request.mode != "live" or snapshot.request.origin != result.origin:
        raise ValueError("Only current live previews can be archived")
    model = WeightRegression(penalty=result.penalty)
    return {
        **inputs_spec(snapshot, model.spec),
        "preview": result.model_dump(mode="json", exclude={"save_key"}),
    }


def inputs_spec(snapshot: Snapshot, model: ModelSpec) -> dict:
    return {
        "aggregation": "observed-daily-v1",
        "zone": snapshot.request.zone,
        "model": model.model_dump(mode="json"),
        "days": [day.model_dump(mode="json") for day in snapshot.days],
    }


def fingerprint(spec: dict) -> str:
    encoded = json.dumps(spec, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def history(
    conn: Connection, owner: UUID, limit: int, key: str | None = None
) -> list[SavedForecast]:
    c = runs.c
    query = select(
        c.id, c.cutoff_at, c.zone, c.model_version, c.specification["preview"].label("preview")
    ).where(c.user_id == owner, c.mode == "live", c.specification.has_key("save_key"))
    if key:
        query = query.where(c.specification["save_key"].astext == key)
    rows = conn.execute(query.order_by(c.cutoff_at.desc(), c.id.desc()).limit(limit))
    return [SavedForecast.model_validate(row) for row in rows.mappings()]


def save(conn: Connection, owner: UUID, snapshot: Snapshot, result: Preview) -> SavedForecast:
    """The caller owns the transaction. Never update an earlier forecast."""
    spec = specification(snapshot, result)
    key = fingerprint(spec)
    estimates = projected_points(result)
    if not estimates:
        raise ValueError("No eligible horizon")
    archive(conn, owner, snapshot, {**spec, "save_key": key}, estimates)
    return history(conn, owner, 1, key)[0]


def projected_points(result: Preview) -> list[Point]:
    return [
        Point(horizon_days=p.horizon_days, target_date=p.target_date, predicted_kg=p.predicted_kg)
        for p in result.points
        if p.predicted_kg is not None
    ]


def archive(
    conn: Connection,
    owner: UUID,
    snapshot: Snapshot,
    spec: dict,
    estimates: list[Point],
    reason: str | None = None,
) -> None:
    """Persist one immutable live attempt inside the caller's transaction."""
    if snapshot.request.mode != "live" or bool(estimates) == bool(reason):
        raise ValueError("A live attempt needs either estimates or a reason")
    run_id = conn.scalar(
        insert(runs)
        .values(
            user_id=owner,
            model_version=spec["model"]["version"],
            cutoff_at=snapshot.request.cutoff_at,
            zone=snapshot.request.zone,
            mode="live",
            status="ready" if estimates else "insufficient",
            reason=reason,
            specification=spec,
        )
        .on_conflict_do_nothing()
        .returning(runs.c.id)
    )
    if run_id is None:
        return
    record_ids = {record for day in snapshot.days for record in day.weight_record_ids}
    if record_ids:
        conn.execute(
            inputs.insert(),
            [dict(user_id=owner, run_id=run_id, record_id=record) for record in record_ids],
        )
    if estimates:
        conn.execute(
            points.insert(),
            [
                dict(
                    user_id=owner,
                    run_id=run_id,
                    horizon_days=p.horizon_days,
                    target_date=p.target_date,
                    predicted_kg=p.predicted_kg,
                )
                for p in estimates
            ],
        )
