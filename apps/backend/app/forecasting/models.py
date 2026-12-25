"""Weight models receive immutable daily inputs and return kg by requested horizon."""

from datetime import date, timedelta
from typing import Literal, Protocol, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Horizon = Literal[7, 14, 30, 90]


class Frozen(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class ForecastRequest(Frozen):
    cutoff_at: AwareDatetime
    zone: str
    mode: Literal["live", "backtest"]
    horizons: tuple[Horizon, ...] = (7, 14, 30, 90)
    imputation: Literal["none", "policy"] = "none"

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if not self.horizons or len(set(self.horizons)) != len(self.horizons):
            raise ValueError("Request at least one horizon and omit duplicates")
        try:
            ZoneInfo(self.zone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown reporting zone") from exc
        return self

    @property
    def origin(self) -> date:
        return self.cutoff_at.astimezone(ZoneInfo(self.zone)).date()


class ForecastDay(Frozen):
    date: date
    weight_kg: float | None = Field(gt=0)
    weight_record_ids: tuple[UUID, ...]
    intake_kcal: float | None
    expenditure_kcal: float | None
    steps: float | None
    active_minutes: float | None
    sleep_hours: float | None
    logging_status: str
    estimates: tuple[tuple[str, str], ...]


class Snapshot(Frozen):
    request: ForecastRequest
    days: tuple[ForecastDay, ...]

    @model_validator(mode="after")
    def check_calendar(self) -> Self:
        expected = self.request.origin - timedelta(days=len(self.days))
        for day in self.days:
            if day.date != expected:
                raise ValueError("History must be consecutive and end before the origin")
            if bool(day.weight_record_ids) != (day.weight_kg is not None):
                raise ValueError("Each measured weight requires source revisions")
            if day.intake_kcal is not None and day.logging_status != "complete":
                raise ValueError("Incomplete intake cannot enter the model")
            if day.estimates and self.request.imputation == "none":
                raise ValueError("Estimates disabled for this run")
            expected += timedelta(days=1)
        return self


class ModelSpec(Frozen):
    version: str = Field(min_length=1)
    assumptions: tuple[str, ...]
    parameters: tuple[tuple[str, str | int | float], ...] = ()


class Insufficient(Frozen):
    reason: str = Field(min_length=1)


class WeightModel(Protocol):
    @property
    def spec(self) -> ModelSpec: ...

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        """Apply model-specific eligibility rules before producing estimates."""
        ...


class Point(Frozen):
    horizon_days: Horizon
    target_date: date
    predicted_kg: float = Field(gt=0, strict=True)


class Ready(Frozen):
    status: Literal["ready"] = "ready"
    points: tuple[Point, ...] = Field(min_length=1)


class Unavailable(Insufficient):
    status: Literal["insufficient"] = "insufficient"


class Run(Frozen):
    request: ForecastRequest
    model: ModelSpec
    outcome: Ready | Unavailable


def run_model(model: WeightModel, snapshot: Snapshot) -> Run:
    """Reject faulty model output separately from expected data shortages."""
    request = snapshot.request
    predictions = model.predict(snapshot)
    if isinstance(predictions, Insufficient):
        return Run(
            request=request, model=model.spec, outcome=Unavailable(reason=predictions.reason)
        )
    if predictions.keys() != set(request.horizons):
        raise ValueError("Model must return exactly the requested horizons")
    points = tuple(
        Point(
            horizon_days=h,
            target_date=request.origin + timedelta(days=h),
            predicted_kg=predictions[h],
        )
        for h in request.horizons
    )
    return Run(request=request, model=model.spec, outcome=Ready(points=points))
