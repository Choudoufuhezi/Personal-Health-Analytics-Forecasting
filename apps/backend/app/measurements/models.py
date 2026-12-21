from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db import Dataset
from app.schema_v1 import metrics

Mass = Annotated[Decimal, Field(gt=0, max_digits=7, decimal_places=3)]
Method = Literal["measured", "estimated", "unknown"]


def resolve_time(value: datetime, zone_name: str) -> datetime:
    """Only accept a wall time with a unique, round-trippable UTC instant."""
    try:
        zone = ZoneInfo(zone_name)
        if value.tzinfo is not None:
            return value.astimezone(UTC)
        candidates = {value.replace(tzinfo=zone, fold=fold).astimezone(UTC) for fold in (0, 1)}
        valid = [
            instant
            for instant in candidates
            if instant.astimezone(zone).replace(tzinfo=None) == value
        ]
    except (ZoneInfoNotFoundError, ValueError, OverflowError, OSError) as error:
        raise ValueError("Invalid zone or time") from error
    if len(valid) != 1:
        raise ValueError("Nonexistent or ambiguous local time. Check the time or supply an offset")
    return valid[0]


class Measurement(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
        json_schema_extra={
            "examples": [
                {
                    "measured_at": "2025-02-01T08:00:00-08:00",
                    "zone": "America/Vancouver",
                    "weight_kg": 78.2,
                    "methods": {"weight_kg": "measured"},
                }
            ]
        },
    )

    measured_at: datetime
    zone: str = Field(min_length=1, max_length=100)
    weight_kg: Mass | None = None
    body_fat_pct: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    lean_mass_kg: Mass | None = None
    skeletal_muscle_kg: Mass | None = None
    waist_cm: Decimal | None = Field(default=None, gt=0, max_digits=6, decimal_places=2)
    methods: dict[str, Method] = Field(default_factory=dict)

    @field_validator("measured_at", mode="before")
    @classmethod
    def require_timestamp(cls, value):
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or len(value) < 16 or value[10] not in "T ":
            raise ValueError("Expected an ISO date and time")
        return value

    @model_validator(mode="after")
    def normalize(self) -> Self:
        self.measured_at = resolve_time(self.measured_at, self.zone)
        present = [name for name in metrics if getattr(self, name) is not None]
        if not present:
            raise ValueError("At least one measurement is required")
        if self.methods.keys() - set(present):
            raise ValueError("Only supplied measurements may have methods")
        self.methods = {name: self.methods.get(name, "unknown") for name in present}
        return self


class SavedMeasurement(Measurement):
    model_config = ConfigDict(json_schema_extra={})
    id: UUID
    revision: int
    source: str
    quality: str
    dataset: Dataset
    bmi: Decimal | None


class RowIssue(BaseModel):
    row_number: int
    code: str
    field_name: str | None = None


class ImportReport(BaseModel):
    dataset: Dataset
    run_id: UUID
    status: str
    accepted: int
    measurement_ids: list[UUID]
    duplicates: int
    rejected: int
    issues: list[RowIssue]
