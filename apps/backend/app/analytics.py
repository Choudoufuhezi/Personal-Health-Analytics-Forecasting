"""Read current dbt views. All dates are inclusive local calendar dates."""

from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime
from sqlalchemy import select, text

from app.analytics_models import BodyTrend, Coverage, DailyHealth, WeeklySummary
from app.db import Dataset, check_identity, engine
from app.forecasting.history import daily_inputs, load_snapshot, model_day, revision_cutoff
from app.forecasting.models import ForecastRequest
from app.forecasting.preview import Preview, preview
from app.imputation import Features, build_features
from app.profiles import local_owner
from app.schema_v1 import profiles

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])


class AnalyticsQuery(StrEnum):
    daily = """
        select *
        from analytics.mart_daily_features
        where user_id = :owner
            and date between :start and :end
        order by date
    """

    trends = """
        select *
        from analytics.mart_body_trends
        where user_id = :owner
            and date between :start and :end
        order by date
    """

    # Include each intersecting week in full, even for a single-day request.
    weekly = """
        select *
        from analytics.mart_weekly_summary
        where user_id = :owner
            and first_date <= :end
            and last_date >= :start
        order by week_start
    """

    quality = """
        with days as (
            select metric, date, observed
            from analytics.mart_data_quality
            where user_id = :owner and date between :start and :end
        ),
        totals as (
            select
                metric,
                count(*) as expected_days,
                count(*) filter (where observed) as observed_days,
                count(*) filter (where not observed) as missing_days,
                round(100.0 * count(*) filter (where observed) / count(*), 2) as coverage_pct,
                max(date) filter (where observed) as last_observed
            from days
            group by metric
        ),
        missing as (
            -- Consecutive missing dates share an anchor, including gaps at either edge.
            select metric, date,
                date - cast(row_number() over (partition by metric order by date) as int) as anchor
            from days
            where not observed
        ),
        gaps as (
            select metric, min(date) as first_day, max(date) as last_day, count(*) as length
            from missing
            group by metric, anchor
        ),
        patterns as (
            select metric, max(length) as longest_gap_days,
                jsonb_agg(jsonb_build_object('start', first_day, 'end', last_day, 'days', length)
                          order by first_day) as gaps
            from gaps
            group by metric
        )
        select totals.*, coalesce(longest_gap_days, 0) as longest_gap_days,
               coalesce(gaps, '[]'::jsonb) as gaps
        from totals left join patterns using (metric)
        order by metric
    """


class AnalyticsWindow:
    """Resolve an inclusive date range and read it from the selected local store."""

    def __init__(
        self, dataset: Dataset = Dataset.demo, start: date | None = None, end: date | None = None
    ):
        self.dataset = dataset
        self.start = start or date.min
        self.end = end or date.max
        if self.start > self.end:
            raise HTTPException(422, "start must not be later than end")

    def read(self, query: AnalyticsQuery):
        with engine(self.dataset).connect() as conn:
            check_identity(conn, self.dataset)
            params = {"owner": local_owner(conn), "start": self.start, "end": self.end}
            return conn.execute(text(query.value), params).mappings().all()


DateWindow = Annotated[AnalyticsWindow, Depends()]


@router.get("/daily", response_model=list[DailyHealth])
def daily(window: DateWindow):
    """One row per calendar day between the first and last accepted observations."""
    return window.read(AnalyticsQuery.daily)


@router.get("/body-trends", response_model=list[BodyTrend])
def trends(window: DateWindow):
    """Compute trailing statistics before filtering the displayed dates."""
    return window.read(AnalyticsQuery.trends)


@router.get("/weekly", response_model=list[WeeklySummary])
def weekly(window: DateWindow):
    """Select whole Monday-based weeks intersecting the requested range."""
    return window.read(AnalyticsQuery.weekly)


@router.get("/quality", response_model=list[Coverage])
def quality(window: DateWindow):
    """Coverage over calendar days shared by the requested range and recorded history."""
    return window.read(AnalyticsQuery.quality)


@router.get("/forecast-features")
def forecast_features(
    window: DateWindow, cutoff_at: AwareDatetime | None = None, retrospective: bool = False
) -> list[Features]:
    """Supply both end (local date) and cutoff_at (known revisions) for replay."""
    if cutoff_at and window.end == date.max:
        raise HTTPException(422, "Historical replay requires a local end date")
    with engine(window.dataset).connect() as conn:
        check_identity(conn, window.dataset)
        owner = local_owner(conn)
        zone = conn.execute(
            select(profiles.c.timezone).where(profiles.c.user_id == owner)
        ).scalar_one()
        now = conn.scalar(text("select transaction_timestamp()"))
        as_of = min(now, cutoff_at) if cutoff_at else now
        closed_before = as_of.astimezone(ZoneInfo(zone)).date()
        with revision_cutoff(conn, cutoff_at):
            rows = daily_inputs(conn, owner, window.end)
    features = build_features(rows, retrospective=retrospective, closed_before=closed_before)
    return [row for row in features if row.date >= window.start]


@router.get("/weight-preview")
def weight_preview(
    dataset: Dataset, end: date | None = None, model: Literal["ols", "ridge"] = "ridge"
) -> Preview:
    """Personal uses known revisions and completed local days. Demo uses event time."""
    if end is not None and end > date.max - timedelta(days=91):
        raise HTTPException(422, "End date exceeds forecast calendar")
    with engine(dataset).connect() as conn:
        check_identity(conn, dataset)
        owner = local_owner(conn)
        profile = conn.execute(select(profiles).where(profiles.c.user_id == owner)).one()
        if profile.hide_weight:
            raise HTTPException(403, "Weight is hidden by the profile")
        if dataset == Dataset.personal:
            zone = ZoneInfo(profile.timezone)
            now = conn.scalar(text("select transaction_timestamp()")).astimezone(zone)
            cutoff = now
            if end is not None and end < now.date() - timedelta(days=1):
                cutoff = datetime.combine(end + timedelta(days=1), time.min, zone)
            request = ForecastRequest(
                cutoff_at=cutoff,
                zone=profile.timezone,
                mode="live" if cutoff == now else "backtest",
            )
            snapshot = load_snapshot(conn, dataset, request)
            return preview(snapshot.days, request.origin, model, calibrate=False)
        if end is None:
            raise HTTPException(422, "Demo requires a history end date")
        rows = daily_inputs(conn, owner, end)
        weights = conn.execute(
            text("""
            select date, array_agg(record_id order by record_id) as ids
            from staging.stg_body_measurements where user_id=:owner and date<=:end
            and methods->>'weight_kg'='measured' and weight_kg is not null group by date
        """),
            {"owner": local_owner(conn), "end": end},
        )
        ids = {day: tuple(records) for day, records in weights}
    if not rows or rows[-1].date != end:
        raise HTTPException(422, "Select a date within demo history")
    days = tuple(model_day(row, ids.get(row.date, ())) for row in build_features(rows, "none"))
    return preview(days, end + timedelta(days=1), model)
