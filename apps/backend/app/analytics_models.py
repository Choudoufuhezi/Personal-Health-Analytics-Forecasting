"""Response fields shared by the analytics endpoints and their OpenAPI documentation."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class DailyHealth(BaseModel):
    date: date

    weight_kg: float | None
    weight_mean_kg: float | None
    weight_min_kg: float | None
    weight_max_kg: float | None
    body_fat_pct: float | None
    lean_mass_kg: float | None
    skeletal_muscle_kg: float | None
    waist_cm: float | None
    measurement_count: int
    measured_weight_count: int
    other_weight_count: int
    body_record_ids: list[UUID] | None

    activity_source: str | None
    activity_record_id: UUID | None
    steps: int | None
    distance_km: float | None
    active_minutes: float | None
    energy_expenditure_kcal: float | None

    sleep_hours: float | None
    sleep_session_count: int
    first_sleep_start: datetime | None
    last_sleep_end: datetime | None
    sleep_record_ids: list[UUID] | None
    has_overlap: bool | None
    incomplete_sleep: bool | None

    missing_weight: bool
    missing_activity: bool
    missing_sleep: bool


class BodyTrend(BaseModel):
    date: date

    weight_kg: float | None
    weight_ma_7d: float | None
    weight_ma_14d: float | None
    weight_ma_30d: float | None

    weight_observations_7d: int
    weight_observations_14d: int
    weight_observations_30d: int

    weight_std_7d: float | None
    weight_median_7d: float | None
    weight_change_7d: float | None
    weight_change_30d: float | None


class WeeklySummary(BaseModel):
    week_start: date
    first_date: date
    last_date: date
    calendar_days: int

    avg_weight_kg: float | None
    weight_days: int
    total_steps: int | None
    steps_days: int
    avg_sleep_hours: float | None
    sleep_days: int
    avg_energy_kcal: float | None
    energy_days: int


class Coverage(BaseModel):
    metric: str
    expected_days: int
    observed_days: int
    missing_days: int
    coverage_pct: float
    last_observed: date | None
