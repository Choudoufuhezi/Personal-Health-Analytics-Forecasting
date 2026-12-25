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

    expenditure_origin: str | None
    nutrition_record_id: UUID | None
    nutrition_source: str | None
    nutrition_logging_status: str
    meal_record_ids: list[UUID] | None
    energy_intake_kcal: float | None
    protein_g: float | None
    carbohydrate_g: float | None
    fat_g: float | None
    energy_balance_kcal: float | None
    missing_intake: bool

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

    intake_ma_7d: float | None
    intake_observations_7d: int
    intake_lag_1d: float | None
    expenditure_ma_7d: float | None
    expenditure_observations_7d: int
    expenditure_lag_1d: float | None
    balance_ma_7d: float | None
    balance_observations_7d: int
    balance_lag_1d: float | None
    steps_ma_7d: float | None
    steps_observations_7d: int
    steps_lag_1d: float | None
    sleep_ma_7d: float | None
    sleep_observations_7d: int
    sleep_lag_1d: float | None
    active_minutes_ma_7d: float | None
    active_minutes_observations_7d: int
    active_minutes_lag_1d: float | None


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
    avg_energy_intake_kcal: float | None
    intake_days: int
    avg_protein_g: float | None
    protein_days: int
    avg_carbohydrate_g: float | None
    carbohydrate_days: int
    avg_fat_g: float | None
    fat_days: int
    avg_energy_balance_kcal: float | None
    balance_days: int


class MissingInterval(BaseModel):
    start: date
    end: date
    days: int


class Coverage(BaseModel):
    metric: str
    expected_days: int
    observed_days: int
    missing_days: int
    coverage_pct: float
    last_observed: date | None
    longest_gap_days: int
    gaps: list[MissingInterval]
