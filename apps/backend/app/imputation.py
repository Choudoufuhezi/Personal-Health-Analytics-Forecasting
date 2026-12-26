"""Calendar-day features. Inputs must be a dense, single-owner, as-of snapshot."""

from datetime import date
from statistics import median
from typing import Literal

from pydantic import BaseModel

SIGNALS = ("weight", "steps", "active_minutes", "sleep", "intake", "expenditure")
FILLABLE = ("steps", "active_minutes", "sleep", "expenditure")
Strategy = Literal["none", "forward", "mean", "median", "weekday", "policy"]


class Inputs(BaseModel):
    date: date
    weight: float | None = None
    steps: float | None = None
    active_minutes: float | None = None
    sleep: float | None = None
    intake: float | None = None
    expenditure: float | None = None
    has_overlap: bool | None = None
    incomplete_sleep: bool | None = None
    nutrition_logging_status: Literal["complete", "partial", "unknown", "missing"] = "missing"


class Signal(BaseModel):
    observed: float | None
    value: float | None
    is_missing: bool
    is_imputed: bool
    method: str | None
    days_since_observed: int | None
    missing_streak: int
    observations_7d: int
    reason: str | None = None


class Features(BaseModel):
    date: date
    signals: dict[str, Signal]
    nutrition_logging_status: str
    logging_completion_rate_7d: float
    logging_completion_rate_30d: float
    balance_kcal: float | None
    balance_is_imputed: bool
    regression_eligible: bool
    retrospective_weight_kg: float | None = None


def estimate(
    history: list[float | None], key: str, strategy: Strategy
) -> tuple[float | None, str | None]:
    if strategy == "none":
        return None, None
    if strategy == "forward":
        return next((x for x in reversed(history[-2:]) if x is not None), None), "forward"
    if strategy == "weekday" or (strategy == "policy" and key == "sleep"):
        peers = [x for x in history[-7:-29:-7] if x is not None]
        if len(peers) >= 3:
            return median(peers), "weekday_median_4w"
        if strategy == "weekday":
            return None, None
    week = [x for x in history[-7:] if x is not None]
    if len(week) < 4:
        return None, None
    if strategy == "mean":
        return sum(week) / len(week), "mean_7d"
    return median(week), "median_7d"


def build_features(
    rows: list[Inputs],
    strategy: Strategy = "policy",
    *,
    retrospective: bool = False,
    closed_before: date | None = None,
) -> list[Features]:
    history: dict[str, list[float | None]] = {key: [] for key in SIGNALS}
    last: dict[str, int] = {}
    completed: list[bool] = []
    result: list[Features] = []
    for i, row in enumerate(rows):
        if i and (row.date - rows[i - 1].date).days != 1:
            raise ValueError("Expected consecutive calendar dates")
        complete = row.nutrition_logging_status == "complete" and row.intake is not None
        completed.append(complete)
        signals = {}
        for key in SIGNALS:
            observed = getattr(row, key)
            if observed is not None:
                last[key] = i
            age = i - last[key] if key in last else None
            streak = age if age is not None else i + 1
            value = observed
            method: str | None = None
            reason: str | None = None
            if key == "intake" and not complete:
                value = None
                reason = row.nutrition_logging_status
            elif key == "sleep" and (row.has_overlap or row.incomplete_sleep):
                reason = "overlap" if row.has_overlap else "incomplete"
                value = None
            elif observed is None and key in FILLABLE and age in (1, 2):
                value, method = estimate(history[key], key, strategy)
            history[key].append(observed)
            signals[key] = Signal(
                observed=observed,
                value=value,
                method=method if value is not None else None,
                is_missing=observed is None,
                is_imputed=observed is None and value is not None,
                days_since_observed=age,
                missing_streak=streak,
                observations_7d=sum(x is not None for x in history[key][-7:]),
                reason=reason,
            )
        intake = signals["intake"].value
        expenditure = signals["expenditure"].value
        closed = closed_before is None or row.date < closed_before
        balance = (
            intake - expenditure
            if closed and intake is not None and expenditure is not None
            else None
        )
        result.append(
            Features(
                date=row.date,
                signals=signals,
                nutrition_logging_status=row.nutrition_logging_status,
                logging_completion_rate_7d=sum(completed[-7:]) / len(completed[-7:]),
                logging_completion_rate_30d=sum(completed[-30:]) / len(completed[-30:]),
                balance_kcal=balance,
                balance_is_imputed=balance is not None and signals["expenditure"].is_imputed,
                regression_eligible=balance is not None
                and row.weight is not None
                and signals["steps"].value is not None
                and signals["sleep"].value is not None,
            )
        )
    if retrospective:
        interpolate_weight(result)
    return result


def interpolate_weight(rows: list[Features]) -> None:
    """Write only a separate display estimate for gaps bounded by measurements."""
    left = None
    for i, row in enumerate(rows):
        weight = row.signals["weight"].observed
        if weight is None:
            continue
        if left is not None:
            start, previous = left
            if 2 <= i - start <= 3:
                for j in range(start + 1, i):
                    rows[j].retrospective_weight_kg = previous + (weight - previous) * (
                        j - start
                    ) / (i - start)
        left = i, weight
