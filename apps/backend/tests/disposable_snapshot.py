"""Run explicitly with compose.regression.yaml. Writer commits require a disposable DB."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import Dataset, check_identity, engine
from app.forecasting import history, schedule
from app.forecasting.baselines import MovingAverage
from app.forecasting.models import ForecastRequest
from app.measurements.models import Measurement
from app.measurements.store import MeasurementStore
from app.profiles import local_owner


def record_weight(writer, instant, weight):
    store = MeasurementStore(writer, Dataset.demo, writing=True)
    reading = Measurement(
        measured_at=instant, zone="UTC", weight_kg=weight, methods={"weight_kg": "measured"}
    )
    return store.create(reading, uuid4()).id


@pytest.mark.parametrize(
    "isolation,day,visible", [("READ COMMITTED", 20, True), ("REPEATABLE READ", 21, False)]
)
def test_commit_between_forecast_reads(monkeypatch, isolation, day, visible):
    database = engine(Dataset.demo)
    instant = datetime(2024, 12, day, 12, tzinfo=UTC)
    with database.connect() as writer, database.connect() as reader:
        check_identity(writer, Dataset.demo)
        marker = writer.scalar(
            text("select current_setting('trajectory.disposable_snapshot_test', true)")
        )
        if marker != "on":
            pytest.fail("Requires the disposable regression database")
        early = record_weight(writer, instant, 75)
        reader.execution_options(isolation_level=isolation)
        cutoff = reader.scalar(text("select transaction_timestamp()"))
        request = ForecastRequest(cutoff_at=cutoff, mode="live", zone="UTC")
        read_daily = history.daily_inputs
        later = []

        def commit_after_daily(conn, owner, end):
            rows = read_daily(conn, owner, end)
            assert all(r.weight is None for r in rows if r.date == instant.date())
            # Deterministic barrier between the dbt mart and measured-weight queries.
            writer.commit()
            later.append(record_weight(writer, instant, 95))
            writer.commit()
            return rows

        with monkeypatch.context() as patch:
            patch.setattr(history, "daily_inputs", commit_after_daily)
            snapshot = history.load_snapshot(reader, Dataset.demo, request)

        assert len(later) == 1
        observed = next((d for d in snapshot.days if d.date == instant.date()), None)
        if visible:
            assert observed is not None and observed.weight_kg == 75
            assert observed.weight_record_ids == (early,)
        else:
            assert observed is None or observed.weight_kg is None

        schedule.save_baseline(reader, local_owner(reader), snapshot, MovingAverage())
        run = reader.execute(
            text("select id, cutoff_at, specification from forecasting.forecast_runs")
        ).one()
        assert run.cutoff_at == cutoff
        assert run.specification["days"] == [d.model_dump(mode="json") for d in snapshot.days]
        ids = set(reader.scalars(text("select record_id from forecasting.forecast_inputs")))
        assert (early in ids) == visible
        assert later[0] not in ids
        reader.rollback()

        # A fresh reader with the original cutoff sees only the earlier transaction.
        replay = history.load_snapshot(reader, Dataset.demo, request)
        measured = next(d for d in replay.days if d.date == instant.date())
        assert measured.weight_record_ids == (early,) and measured.weight_kg == 75
