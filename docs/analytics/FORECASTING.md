# Weight forecasting interface

Milestone 2.3.1 defines the internal Python boundary for baseline models. Milestone 2.3.2 adds the first internal estimator. The [regression preview](REGRESSION.md) runs on Demo and signed-in Personal data. Saved forecasts remain planned.

## Run a model

The caller supplies a connection for one dataset, a validated request and a model implementing [WeightModel](../../apps/backend/app/forecasting/models.py). Reuse one frozen snapshot to compare models on the same inputs.

```python
from app.forecasting.history import load_snapshot
from app.forecasting.naive import NaiveForecast
from app.forecasting.models import ForecastRequest, run_model

request = ForecastRequest(
    cutoff_at=cutoff,  # timezone-aware, no later than transaction start
    zone="America/Vancouver",
    mode="backtest",
    horizons=(7, 14, 30, 90),
    imputation="none",
)
snapshot = load_snapshot(conn, dataset, request)
run = run_model(NaiveForecast(), snapshot)
```

Use a consistent database snapshot for comparisons with concurrent writes. The loader checks database identity and scopes queries to the local owner. Each model receives immutable daily values without database access from the runner. The tests use a fixture model with predetermined outputs to exercise the contract independently of any fitted algorithm.

## Calendar and availability

- The forecast origin is the local date of the cutoff in the frozen run zone. For example, 2026-03-09 05:00 UTC falls on March 8 in Vancouver. Inputs end March 7. The seven-day target is March 15, even across a daylight saving transition.
- The [history loader](../../apps/backend/app/forecasting/history.py) applies the same revision cutoff as the analytics endpoint, before selecting current revisions. It restores any enclosing cutoff after success or failure. Creation timestamps approximate visibility. Data imported later are absent at earlier cutoffs.
- Regroup measured weights by instant in the run zone. Retain the daily median in kg and all contributing revision IDs. Other streams retain their source-local daily assignments. Zone changes can therefore affect alignment with those streams.
- Build a dense calendar through yesterday, including trailing gaps. Empty history yields an empty tuple. A model must explicitly check recency and minimum evidence.
- Use [observations only](IMPUTATION.md) by default. Opt into `policy` to allow short estimates for activity, expenditure or sleep. Each estimate carries its signal and method. The model never receives retrospective weight interpolation or partial intake as a numeric input.

## Naive forecast

[NaiveForecast](../../apps/backend/app/forecasting/naive.py) implements the persistence benchmark `naive-v1`. It assumes the last measured daily median remains constant. There are no fitted parameters, trend, imputed weights or prediction intervals.

Let $D$ be the local forecast origin and $t$ the most recent completed local day with a measured median $w_t$. The prediction for every requested horizon $h$ is

$$
\hat{w}_{D+h} = w_t, \qquad 1 \le D-t \le 7.
$$

The seven-day age limit is provisional. The model needs one day with a measurement in that window. Missing measurements throughout history and a stale last measurement return different reasons with zero points. Even if other models use the optional imputation policy on the same snapshot, this baseline reads only measured weight.

For example, with an origin of January 1, December 25 qualifies and December 24 is stale. If December 30 has readings of 80 and 84 kg and December 31 has only an estimate, the baseline returns 82 kg for January 8, January 15, January 31 and April 1 in 2026. This flat line provides a reference for future error comparisons at matching origins and horizons.

[Tests](../../apps/backend/tests/test_naive.py) exercise a synthetic 2025 calendar under a same-day availability assumption, and separately verify the real revision-aware loader in a rolled-back Demo transaction. The synthetic example checks forecast generation only. It does not measure accuracy.

## Adding a model

Supply a versioned `ModelSpec` with parameters and assumptions. Implement `predict(snapshot)`. Return a dictionary of kg for the exact requested horizons, or `Insufficient(reason=...)` with a nonempty reason and no points. Eligibility belongs to the model. The dashboard counts remain provisional.

The runner generates local target dates in request order and rejects missing or extra horizons and invalid weights. Invalid model output is a programming error. A valid run has either a ready outcome with points or an insufficient outcome with a reason. No uncertainty bands or ensemble are inferred.

## Live forecasts

[Moving average, exponential smoothing and walk-forward evaluation](BACKTESTING.md) now use this interface. The Demo preview fits [direct change regressions](REGRESSION.md) independently per horizon. Personal supports [manual saves](../api/API_CONTRACTS.md) for live Ridge and OLS projections. A single transaction captures the model specification, time zone, input snapshot, source weight revisions and eligible forecast points. The saved preview retains full precision. Point rows use four decimal places in kg. The database accepts 7, 14, 30 and 90 days plus 180 reserved for later work.

## Daily schedule

The separate [APScheduler process](../../apps/backend/app/forecasting/scheduler.py) checks Personal on startup and every minute. The first check at or after 08:00 in the current IANA profile zone starts today's batch. Docker may have been asleep. Use the real transaction start as the cutoff and skip missed dates. The phone clock and server time zone do not set the schedule. A time zone change affects future checks. Already saved dates stay frozen. Weight hiding pauses generation and target checks.

Moving average, exponential smoothing, OLS and Ridge share one repeatable-read snapshot of data through yesterday. Regressions can save partial horizons. A model with no eligible horizon records an insufficient attempt with a reason. A transaction lock, a unique daily index and atomic writes protect retries. Failures roll back and retry on the next check. Manual saves and scheduled attempts are independent.

The latest dbt views reflect committed changes. Edits refresh the live dashboard but never replace the morning batch. Today's measurement can enter tomorrow's run. Meal totals require complete days for training. Fitbit sync remains manual.

For both manual and scheduled points the worker checks whether each target day closed in the original run zone. It appends the measured daily median or a missing observation. On body revisions and restarts it also revisits prior targets, appending only changed medians or withdrawals. Missing observations do not count as zero. See the Accuracy dashboard for aggregate errors.

## Accuracy dashboard

Select a horizon in **Accuracy**. 7D means each prediction targeted the seventh calendar day after its issue date. Every saved issue date for that horizon contributes to history. The chart shows up to 45 attempts through the latest score, spaced by attempt. The history filter and chart window do not change the summary.

- **Personal** reads immutable live runs and the newest recorded evaluation per point. It never refits a model. The scheduled and manual archives stay separate. Each manual save counts independently, including different snapshots on one day.
- **Demo** replays the fixed fictional 2025 generator using observed inputs, an expanding window and next-day data availability. It ignores local edits and never writes runs. Only this synthetic replay is cached.
- **Insufficient** means the model issued no estimate for this horizon. **Pending** means the target day has yet to close in the run zone. **Awaiting check** means the closed target lacks a worker evaluation. **Missing weight** includes withdrawn outcomes. **Scored** requires a measured target median. A late edit can change the latest evaluation after the next scheduler check.
- Signed error in kg equals predicted minus measured. MAE averages absolute errors. RMSE takes the square root of mean squared errors. Bias averages signed errors. Positive bias indicates overprediction. Zero error is a valid score. Empty samples have no error metrics.
- The model panel uses every scored row for that version. Comparison uses only scored batches shared by every displayed version with identical cutoff, zone, target and measured outcome. Manual runs do not compete. Select a model to inspect it and filter history to shared scores. The app never changes the production model based on these results. Small samples, selective availability and overlapping horizons limit interpretation.
- Coverage counts inclusive hits among scored intervals at each nominal level. Personal has no calibrated bounds yet. Demo forms a 90% interval from the higher empirical 90th percentile of at least 30 absolute errors of the same model and horizon whose targets closed before the issue date. Coverage is descriptive and may differ from 90%.
