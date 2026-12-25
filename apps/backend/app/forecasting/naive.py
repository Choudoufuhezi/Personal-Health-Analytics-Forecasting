"""Persistence benchmark for measured daily body weight."""

from app.forecasting.models import Horizon, Insufficient, ModelSpec, Snapshot

MAX_AGE_DAYS = 7


class NaiveForecast:
    spec = ModelSpec(
        version="naive-v1",
        assumptions=("The latest measured daily median stays constant at every horizon.",),
        parameters=(
            ("minimum_observations", 1),
            ("max_age_days", MAX_AGE_DAYS),
            ("imputation", "none"),
        ),
    )

    def predict(self, snapshot: Snapshot) -> dict[Horizon, float] | Insufficient:
        for day in reversed(snapshot.days):
            if day.weight_kg is None:
                continue
            age = (snapshot.request.origin - day.date).days
            if age > MAX_AGE_DAYS:
                return Insufficient(
                    reason=f"Last measured weight is {age} days old. Maximum age is {MAX_AGE_DAYS} days."
                )
            return {h: day.weight_kg for h in snapshot.request.horizons}
        return Insufficient(reason="No measured weight is available before the forecast origin.")
