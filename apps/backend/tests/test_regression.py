from datetime import timedelta
from uuid import UUID

import pytest

from app.forecasting.comparison import demo_inputs
from app.forecasting.history import model_day
from app.forecasting.models import Insufficient
from app.forecasting.preview import calibration_errors, preview
from app.forecasting.regression import WeightRegression, fit, predictors, training
from app.imputation import build_features
from app.seed import START


def history(policy="policy"):
    return tuple(
        model_day(f, (UUID(int=i + 1),) if f.signals["weight"].observed is not None else ())
        for i, f in enumerate(build_features(demo_inputs(), policy))
    )


def test_target_alignment_and_no_future_features():
    days = history()
    samples = training(days, 30, False)
    assert len(samples) >= 60
    for s in samples:
        assert (s.target - s.origin).days == 30
        assert s.x.baseline_date < s.origin
        assert s.target <= days[-1].date
        assert days[(s.target - START).days].weight_kg == pytest.approx(s.x.kg + s.change_kg)
    n = (samples[-1].origin - START).days
    assert samples[-1].x == predictors(days[:n], n, False)
    assert samples[-1].x == predictors(days[:n] + (days[0],), n, False)


def test_missing_inputs_and_policy():
    days = history()
    assert predictors(days, 7, False) is None
    changed = days[:-1] + (
        days[-1].model_copy(update={"steps": 99999, "estimates": (("steps", "median_7d"),)}),
    )
    assert (
        predictors(changed, len(days), True).values[4]
        > predictors(changed, len(days), False).values[4]
    )
    assert (
        predictors(
            days[:-7] + tuple(d.model_copy(update={"intake_kcal": None}) for d in days[-7:]),
            len(days),
            True,
        )
        is None
    )


@pytest.mark.parametrize("penalty", [0, 1])
def test_diagnostics_and_matured_pairs(penalty):
    days = history()
    samples = training(days, 7, False)
    x = samples[-1].x
    assert isinstance(fit(samples[:59], x, penalty), Insufficient)
    model = fit(samples[:60], x, penalty)
    assert model.pairs == 60 and len(model.standardized_coefficients) == 8
    assert model.residual_rmse_kg >= 0
    constant = fit([samples[0]] * 60, x, penalty)
    assert constant.rank == 0 and constant.condition is None
    assert constant.change_kg == pytest.approx(samples[0].change_kg)
    assert calibration_errors(samples[:60], penalty) == []
    with pytest.raises(ValueError):
        WeightRegression(-1)


@pytest.mark.anyio
async def test_preview_api(client):
    url = "/api/v1/analytics/weight-preview"
    params = {"dataset": "demo", "end": "2025-12-31"}
    for name in ("ridge", "ols"):
        response = await client.get(url, params={**params, "model": name})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["origin"] == "2026-01-01"
        assert payload["baseline_date"] == "2025-12-31"
        assert payload["model"] == name
        assert [p["horizon_days"] for p in payload["points"]] == [7, 14, 30, 90]
        for p in payload["points"]:
            assert p["predicted_kg"] == pytest.approx(payload["baseline_kg"] + p["change_kg"])
            assert p["pairs"] >= 60
            assert (p["radius_kg"] is not None) == (p["calibration_count"] >= 30)
    assert (await client.get(url, params={**params, "dataset": "personal"})).status_code == 401
    assert (await client.get(url, params={**params, "model": "other"})).status_code == 422


def test_early_preview_does_not_use_later_history():
    days = history()
    result = preview(days[:45], START + timedelta(days=45), "ridge")
    assert all(p.predicted_kg is None and p.reason for p in result.points)
    with pytest.raises(ValueError):
        preview(days, START + timedelta(days=45), "ridge")


@pytest.mark.anyio
async def test_personal_preview_guards_and_cutoffs(client, db, monkeypatch):
    """Exercise the authenticated route with a synthetic transaction and no personal store."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from app import analytics, main
    from app.db import Dataset
    from app.forecasting.models import Snapshot

    path = "/api/v1/analytics/weight-preview?dataset=personal"
    assert (await client.get(path)).status_code == 401
    monkeypatch.setattr(main, "session_owner", lambda request: "fictional")
    requests = []
    days = history("none")

    def fake_snapshot(conn, dataset, request):
        assert conn is db and dataset == Dataset.personal
        requests.append(request)
        return Snapshot(
            request=request, days=days if request.origin.isoformat() == "2026-01-01" else ()
        )

    def verify(conn, dataset):
        assert conn is db and dataset == Dataset.personal

    monkeypatch.setattr(analytics, "check_identity", verify)
    monkeypatch.setattr(analytics, "load_snapshot", fake_snapshot)
    db.execute(text("update app.user_profiles set timezone='America/Vancouver', hide_weight=false"))
    result = await client.get(path)
    assert result.status_code == 200
    assert requests[-1].mode == "live"
    assert requests[-1].cutoff_at == db.scalar(text("select transaction_timestamp()"))
    assert all(
        p["missing_pairs"] == 60 and p["predicted_kg"] is None for p in result.json()["points"]
    )
    result = await client.get(path + "&end=2025-12-31&model=ols")
    assert requests[-1].cutoff_at == datetime(2026, 1, 1, tzinfo=ZoneInfo("America/Vancouver"))
    assert requests[-1].mode == "backtest"
    assert all(
        p["missing_pairs"] == 0 and p["predicted_kg"] is not None and p["radius_kg"] is None
        for p in result.json()["points"]
    )
    db.execute(text("update app.user_profiles set hide_weight=true"))
    assert (await client.get(path)).status_code == 403
    assert len(requests) == 2


@pytest.mark.anyio
async def test_archive_live_preview(client, db, monkeypatch):
    from sqlalchemy import text

    from app import analytics, main
    from app.forecasting.models import Snapshot

    url = "/api/v1/analytics/weight-forecasts?dataset=personal"
    live = "/api/v1/analytics/weight-preview?dataset=personal"
    assert (await client.post(url)).status_code == 401
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url.replace("personal", "demo"))).status_code == 422
    monkeypatch.setattr(main, "session_owner", lambda request: "fictional")
    monkeypatch.setattr(analytics, "check_identity", lambda conn, dataset: None)
    db.execute(text("update app.user_profiles set hide_weight=false"))
    ids = db.scalars(text("select record_id from app.body_measurements")).all()
    days = history("none")
    length = len(days)

    def fictional(conn, dataset, request):
        rows = tuple(
            day.model_copy(
                update={
                    "date": request.origin - timedelta(days=length - i),
                    "weight_record_ids": (ids[i % len(ids)],) if day.weight_record_ids else (),
                }
            )
            for i, day in enumerate(days[:length])
        )
        return Snapshot(request=request, days=rows)

    monkeypatch.setattr(analytics, "load_snapshot", fictional)
    assert (await client.get(live + "&end=2020-01-01")).json()["save_key"] is None
    original = (await client.get(live)).json()
    body = {"model": "ridge", "save_key": original["save_key"]}
    assert (await client.post(url, json={**body, "model": "ols"})).status_code == 409
    response = await client.post(url, json=body)
    assert response.status_code == 200
    saved = response.json()
    assert saved["preview"] == {**original, "save_key": None}
    assert (await client.post(url, json=body)).json() == saved
    assert db.scalar(text("select count(*) from forecasting.forecast_points")) == 4
    assert db.scalar(text("select count(*) from forecasting.forecast_inputs")) > 0
    length = 130
    assert (await client.post(url, json=body)).status_code == 409
    partial = (await client.get(live)).json()
    assert partial["points"][-1]["reason"]
    body["save_key"] = partial["save_key"]
    other = await client.post(url, json=body)
    assert other.status_code == 200 and other.json()["id"] != saved["id"]
    assert db.scalar(text("select count(*) from forecasting.forecast_points")) < 8
    assert saved in (await client.get(url)).json()
    length = 0
    assert (await client.get(live)).json()["save_key"] is None
    assert (await client.post(url, json=body)).status_code == 409
    db.execute(text("update app.user_profiles set hide_weight=true"))
    assert (await client.get(url)).status_code == 403
    assert (await client.post(url, json=body)).status_code == 403
