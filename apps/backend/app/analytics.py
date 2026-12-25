"""Read current dbt views. All dates are inclusive local calendar dates."""

from datetime import date
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime
from sqlalchemy import text

from app.analytics_models import BodyTrend, Coverage, DailyHealth, WeeklySummary
from app.db import Dataset, check_identity, engine
from app.imputation import Features, Inputs, build_features
from app.profiles import local_owner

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
        # Restore the default for callers sharing a test transaction or pooled connection.
        if cutoff_at:
            conn.execute(
                text("select set_config('trajectory.cutoff_at', :ts, true)"),
                {"ts": cutoff_at.isoformat()},
            )
        data = conn.execute(
            text("""
            select * from analytics.mart_forecast_inputs
            where user_id = :owner and date <= :end order by date
        """),
            {"owner": local_owner(conn), "end": window.end},
        ).mappings()
        rows = [Inputs.model_validate(row) for row in data]
        if cutoff_at:
            conn.execute(text("select set_config('trajectory.cutoff_at', '', true)"))
    features = build_features(rows, retrospective=retrospective)
    return [row for row in features if row.date >= window.start]
