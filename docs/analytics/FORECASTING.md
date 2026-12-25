# Weight forecasting interface

Milestone 2.3.1 defines the internal Python boundary for baseline models. There is no prediction endpoint, production estimator or saved forecast in this milestone.

## Run a model

The caller supplies a connection for one dataset, a validated request and a model implementing [WeightModel](../../apps/backend/app/forecasting/models.py). Reuse one frozen snapshot to compare models on the same inputs.

```python
from app.forecasting.history import load_snapshot
from app.forecasting.models import ForecastRequest, run_model

request = ForecastRequest(
    cutoff_at=cutoff,  # timezone-aware, no later than transaction start
    zone="America/Vancouver",
    mode="backtest",
    horizons=(7, 14, 30, 90),
    imputation="none",
)
snapshot = load_snapshot(conn, dataset, request)
runs = [run_model(model, snapshot) for model in models]
```

Use a consistent database snapshot for comparisons with concurrent writes. The loader checks database identity and scopes queries to the local owner. Each model receives immutable daily values without database access from the runner. The tests use a fixture model with predetermined outputs to exercise the contract independently of any fitted algorithm.

## Calendar and availability

- The forecast origin is the local date of the cutoff in the frozen run zone. For example, 2026-03-09 05:00 UTC falls on March 8 in Vancouver. Inputs end March 7. The seven-day target is March 15, even across a daylight saving transition.
- The [history loader](../../apps/backend/app/forecasting/history.py) applies the same revision cutoff as the analytics endpoint, before selecting current revisions. It restores any enclosing cutoff after success or failure. Creation timestamps approximate visibility. Data imported later are absent at earlier cutoffs.
- Regroup measured weights by instant in the run zone. Retain the daily median in kg and all contributing revision IDs. Other streams retain their source-local daily assignments. Zone changes can therefore affect alignment with those streams.
- Build a dense calendar through yesterday, including trailing gaps. Empty history yields an empty tuple. A model must explicitly check recency and minimum evidence.
- Use [observations only](IMPUTATION.md) by default. Opt into `policy` to allow short estimates for activity, expenditure or sleep. Each estimate carries its signal and method. The model never receives retrospective weight interpolation or partial intake as a numeric input.

## Adding a model

Supply a versioned `ModelSpec` with parameters and assumptions. Implement `predict(snapshot)`. Return a dictionary of kg for the exact requested horizons, or `Insufficient(reason=...)` with a nonempty reason and no points. Eligibility belongs to the model. The dashboard counts remain provisional.

The runner generates local target dates in request order and rejects missing or extra horizons and invalid weights. Invalid model output is a programming error. A valid run has either a ready outcome with points or an insufficient outcome with a reason. No uncertainty bands or ensemble are inferred.

## Remaining work

The next baseline is last measured weight. Moving average, exponential smoothing and regression will share the same boundary. Saved runs require atomic writes of specifications, provenance and points. Before enabling persistence, add an Alembic migration for 14 days. The current database allows 7, 30, 90 and 180 days. The internal baseline interface requests 7, 14, 30 and 90 days and reserves 180 for later evaluation. No database constraints change in this milestone.
