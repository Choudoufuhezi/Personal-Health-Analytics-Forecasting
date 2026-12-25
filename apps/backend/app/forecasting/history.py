"""Select one owner's visible revisions before computing any forecast features."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import Connection, text

from app.db import Dataset, check_identity
from app.forecasting.models import ForecastDay, ForecastRequest, Snapshot
from app.imputation import Features, Inputs, build_features
from app.profiles import local_owner


@contextmanager
def revision_cutoff(conn: Connection, cutoff: datetime | None) -> Iterator[None]:
    """Scope the dbt cutoff to this read, including inside an outer transaction."""
    if cutoff is None:
        yield
        return
    previous = conn.scalar(text("select current_setting('trajectory.cutoff_at', true)"))
    setting = text("select set_config('trajectory.cutoff_at', :ts, true)")
    with conn.begin_nested():
        conn.execute(setting, {"ts": cutoff.isoformat()})
        yield
        conn.execute(setting, {"ts": previous or ""})


def daily_inputs(conn: Connection, owner: UUID, end: date) -> list[Inputs]:
    rows = conn.execute(
        text("""
        select * from analytics.mart_forecast_inputs
        where user_id = :owner and date <= :end order by date
    """),
        {"owner": owner, "end": end},
    ).mappings()
    return [Inputs.model_validate(row) for row in rows]


def model_day(features: Features, ids: tuple[UUID, ...]) -> ForecastDay:
    signals = features.signals
    return ForecastDay(
        date=features.date,
        weight_kg=signals["weight"].observed,
        weight_record_ids=ids,
        intake_kcal=signals["intake"].value,
        expenditure_kcal=signals["expenditure"].value,
        steps=signals["steps"].value,
        active_minutes=signals["active_minutes"].value,
        sleep_hours=signals["sleep"].value,
        logging_status=features.nutrition_logging_status,
        estimates=tuple((key, signal.method) for key, signal in signals.items() if signal.method),
    )


def load_snapshot(conn: Connection, dataset: Dataset, request: ForecastRequest) -> Snapshot:
    check_identity(conn, dataset)
    owner = local_owner(conn)
    if request.cutoff_at > conn.scalar(text("select transaction_timestamp()")):
        raise ValueError("Forecast cutoff cannot be in the future")
    end = request.origin - timedelta(days=1)
    with revision_cutoff(conn, request.cutoff_at):
        history = daily_inputs(conn, owner, end)
        # Chart dates use the capture zone. A run must group the original instants
        # in its own zone, including readings that move across midnight.
        measurements = conn.execute(
            text("""
            select (measured_at at time zone :zone)::date as day,
                   percentile_cont(0.5) within group (order by weight_kg) as kg,
                   array_agg(record_id order by measured_at, record_id) as ids
            from staging.stg_body_measurements
            where user_id = :owner and methods ->> 'weight_kg' = 'measured'
              and weight_kg is not null and (measured_at at time zone :zone)::date <= :end
            group by 1
        """),
            {"owner": owner, "zone": request.zone, "end": end},
        ).all()

    weights = {row.day: row for row in measurements}
    calendar = {row.date: row for row in history}
    # Preserve trailing gaps through yesterday, including days beyond the dbt spine.
    start = min(calendar.keys() | weights.keys(), default=request.origin)
    rows = []
    for offset in range((request.origin - start).days):
        day = start + timedelta(days=offset)
        raw = calendar.get(day) or Inputs(date=day)
        raw.weight = weights[day].kg if day in weights else None
        rows.append(raw)
    features = build_features(rows, request.imputation)
    days = tuple(
        model_day(row, tuple(weights[row.date].ids) if row.date in weights else ())
        for row in features
    )
    return Snapshot(request=request, days=days)
