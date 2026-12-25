"""Constant-level benchmarks. Both consume measured medians only."""

from dataclasses import dataclass
from statistics import fmean

from app.forecasting.models import Horizon, Insufficient, ModelSpec, Snapshot

WINDOW = 7
MIN_OBSERVATIONS = 14
MAX_AGE_DAYS = 7


class MovingAverage:
    spec = ModelSpec(
        version="moving-average-v1",
        assumptions=("All seven completed days have measured weights with equal influence.",),
        parameters=(("window_days", WINDOW), ("imputation", "none")),
    )

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        weights = [d.weight_kg for d in snapshot.days[-WINDOW:] if d.weight_kg is not None]
        if len(weights) < WINDOW:
            return Insufficient(
                reason=f"Measured weight on {len(weights)} of {WINDOW} required days."
            )
        level = fmean(weights)
        return {h: level for h in snapshot.request.horizons}


@dataclass(frozen=True)
class ExponentialSmoothing:
    alpha: float = 0.3

    def __post_init__(self) -> None:
        if not 0 < self.alpha <= 1:
            raise ValueError("Alpha must be in (0, 1]")

    @property
    def spec(self) -> ModelSpec:
        return ModelSpec(
            version="simple-exponential-smoothing-v1",
            assumptions=("Initialize with the first measured median. Skip gaps without updating.",),
            parameters=(
                ("alpha", self.alpha),
                ("minimum_observations", MIN_OBSERVATIONS),
                ("max_age_days", MAX_AGE_DAYS),
                ("imputation", "none"),
            ),
        )

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        level = None
        count = 0
        latest = None
        for day in snapshot.days:
            weight = day.weight_kg
            if weight is None:
                continue
            latest = day.date
            count += 1
            level = weight if level is None else self.alpha * weight + (1 - self.alpha) * level
        if count < MIN_OBSERVATIONS or level is None or latest is None:
            return Insufficient(
                reason=f"Only {count} of {MIN_OBSERVATIONS} measured days available."
            )
        if (snapshot.request.origin - latest).days > MAX_AGE_DAYS:
            return Insufficient(reason=f"No measured weight in the last {MAX_AGE_DAYS} days.")
        return {h: level for h in snapshot.request.horizons}
