"""Frozen SQLAlchemy Core schema for revision 0001. Do not edit after release."""

from sqlalchemy import (
    UUID,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    text,
)
from sqlalchemy import CheckConstraint as Check
from sqlalchemy import UniqueConstraint as Unique
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
schemas = ("app", "raw", "staging", "analytics", "forecasting")
instant = DateTime(timezone=True)


def required(name, datatype, **kwargs):
    return Column(name, datatype, nullable=False, **kwargs)


def owned(name, *fields, schema="app", key="id", mutable=False):
    columns = [
        Column(
            "user_id",
            UUID,
            ForeignKey("app.users.id"),
            nullable=False,
            primary_key=key == "user_id",
        )
    ]
    if key == "id":
        columns.append(
            Column("id", UUID, primary_key=True, server_default=text("gen_random_uuid()"))
        )
    if mutable:
        columns.append(required("updated_at", instant, server_default=text("now()")))
    return Table(
        name,
        metadata,
        *columns,
        required("created_at", instant, server_default=text("now()")),
        *fields,
        *([Unique("user_id", key)] if key in ("id", "record_id") else []),
        schema=schema,
    )


def link(field, parent, target="id"):
    return ForeignKeyConstraint(["user_id", field], [f"{parent}.user_id", f"{parent}.{target}"])


users = Table(
    "users",
    metadata,
    Column("id", UUID, primary_key=True, server_default=text("gen_random_uuid()")),
    required("created_at", instant, server_default=text("now()")),
    schema="app",
)
profiles = owned(
    "user_profiles",
    Column("display_name", Text),
    required("timezone", Text, server_default="America/Vancouver"),
    Column("height_cm", Numeric(6, 2)),
    required("hide_weight", Boolean, server_default=text("false")),
    Check("height_cm > 0 AND height_cm <> 'NaN'"),
    key="user_id",
    mutable=True,
)
sources = owned(
    "data_sources",
    required("source_key", Text),
    required("kind", Text),
    required("priority", Integer),
    required("label", Text),
    Unique("user_id", "source_key"),
    Check(
        "kind IN ('manual','csv','synthetic') AND priority>=0 AND btrim(source_key)<>'' AND btrim(label)<>''"
    ),
    Check("kind <> 'synthetic' OR current_database()='trajectory_demo'"),
    mutable=True,
)
runs = owned(
    "ingestion_runs",
    required("source_id", UUID),
    link("source_id", "app.data_sources"),
    required("request_key", Text),
    required("status", Text),
    Column("finished_at", instant),
    Unique("user_id", "source_id", "request_key"),
    Unique("user_id", "source_id", "id"),
    Check(
        "status IN ('running','complete','partial','failed') AND (status='running')=(finished_at IS NULL) AND (finished_at IS NULL OR finished_at>=created_at)"
    ),
    schema="raw",
    mutable=True,
)
records = owned(
    "source_records",
    required("source_id", UUID),
    required("run_id", UUID),
    ForeignKeyConstraint(
        ["user_id", "source_id", "run_id"],
        ["raw.ingestion_runs.user_id", "raw.ingestion_runs.source_id", "raw.ingestion_runs.id"],
    ),
    required("kind", Text),
    required("event_key", Text),
    required("revision", Integer),
    required("operation", Text),
    required("zone", Text),
    Column("payload", JSONB(none_as_null=True)),
    required("quality", Text),
    Unique("user_id", "source_id", "kind", "event_key", "revision"),
    Check(
        "revision>=1 AND kind IN ('body','activity','sleep') AND quality IN ('accepted','suspect')"
    ),
    Check(
        "(operation='delete' AND payload IS NULL) OR (operation='upsert' AND payload IS NOT NULL AND jsonb_typeof(payload)='object')"
    ),
    Index("ix_records_created", "user_id", "created_at"),
    Index("ix_records_run", "user_id", "source_id", "run_id"),
    schema="raw",
)
issues = owned(
    "quality_events",
    required("run_id", UUID),
    link("run_id", "raw.ingestion_runs"),
    Column("row_number", Integer),
    required("code", Text),
    required("severity", Text),
    Column("field_name", Text),
    Check("row_number>0"),
    Check("severity IN ('info','warning','error')"),
    Index("ix_issues_run", "user_id", "run_id"),
    schema="raw",
)


def observation(name, sort_key, *fields):
    return owned(
        name,
        Column("record_id", UUID, primary_key=True),
        link("record_id", "raw.source_records"),
        *fields,
        Index(f"ix_{name}_time", "user_id", sort_key),
        key="record_id",
    )


metrics = {
    "weight_kg": (7, 3),
    "body_fat_pct": (5, 2),
    "lean_mass_kg": (7, 3),
    "skeletal_muscle_kg": (7, 3),
    "waist_cm": (6, 2),
}
body = observation(
    "body_measurements",
    "measured_at",
    required("measured_at", instant),
    *(Column(k, Numeric(*v)) for k, v in metrics.items()),
    required("methods", JSONB),
    Check("num_nonnulls(" + ",".join(metrics) + ")>0"),
    Check(
        "jsonb_typeof(methods)='object' AND methods - ARRAY['"
        + "','".join(metrics)
        + "']::text[] = '{}'::jsonb"
    ),
    *(
        Check(
            f"({k} IS NOT NULL)=(methods ? '{k}') AND (NOT (methods ? '{k}') OR coalesce(methods->>'{k}','') IN ('measured','estimated','unknown'))"
        )
        for k in metrics
    ),
    *(Check(f"{k}>0 AND {k}<>'NaN'") for k in metrics if k != "body_fat_pct"),
    Check("body_fat_pct BETWEEN 0 AND 100"),
)
activity = observation(
    "activity_daily",
    "local_date",
    required("local_date", Date),
    Column("steps", Integer),
    Column("distance_m", Numeric(12, 2)),
    Column("active_seconds", Integer),
    Column("energy_kcal", Numeric(10, 2)),
    Check("num_nonnulls(steps,distance_m,active_seconds,energy_kcal)>0"),
    Check("steps>=0"),
    Check("active_seconds>=0"),
    Check("distance_m>=0 AND distance_m<>'NaN'"),
    Check("energy_kcal>=0 AND energy_kcal<>'NaN'"),
)
sleep = observation(
    "sleep_sessions",
    "ended_at",
    required("started_at", instant),
    required("ended_at", instant),
    Column("asleep_seconds", Integer),
    Check(
        "ended_at>started_at AND (asleep_seconds IS NULL OR asleep_seconds BETWEEN 0 AND extract(epoch FROM ended_at-started_at))"
    ),
)

forecast_runs = owned(
    "forecast_runs",
    required("model_version", Text),
    required("cutoff_at", instant),
    required("zone", Text),
    required("mode", Text),
    required("status", Text),
    required("specification", JSONB),
    Column("reason", Text),
    Check(
        "cutoff_at<=created_at AND mode IN ('live','backtest') AND jsonb_typeof(specification)='object'"
    ),
    Check("(status='ready' AND reason IS NULL) OR (status='insufficient' AND reason IS NOT NULL)"),
    Index("ix_forecasts_cutoff", "user_id", "cutoff_at"),
    schema="forecasting",
)
inputs = owned(
    "forecast_inputs",
    Column("run_id", UUID, primary_key=True),
    Column("record_id", UUID, primary_key=True),
    link("run_id", "forecasting.forecast_runs"),
    link("record_id", "app.body_measurements", "record_id"),
    Index("ix_forecast_input_record", "user_id", "record_id"),
    schema="forecasting",
    key=None,
)
points = owned(
    "forecast_points",
    required("run_id", UUID),
    link("run_id", "forecasting.forecast_runs"),
    required("horizon_days", Integer),
    required("target_date", Date),
    required("predicted_kg", Numeric(9, 4)),
    Column("lower_kg", Numeric(9, 4)),
    Column("upper_kg", Numeric(9, 4)),
    Column("interval_level", Numeric(5, 4)),
    Unique("user_id", "run_id", "horizon_days"),
    Check("horizon_days IN (7,30,90,180) AND predicted_kg>0 AND predicted_kg<>'NaN'"),
    Check(
        "num_nonnulls(lower_kg,upper_kg,interval_level)=0 OR (num_nonnulls(lower_kg,upper_kg,interval_level)=3 AND lower_kg>0 AND predicted_kg BETWEEN lower_kg AND upper_kg AND upper_kg<>'NaN' AND interval_level>0 AND interval_level<1)"
    ),
    Index("ix_forecast_target", "user_id", "target_date"),
    schema="forecasting",
)
evaluations = owned(
    "forecast_evaluations",
    required("point_id", UUID),
    link("point_id", "forecasting.forecast_points"),
    required("actual_as_of", instant),
    Column("actual_kg", Numeric(9, 4)),
    Unique("user_id", "point_id", "actual_as_of"),
    Check("actual_as_of<=created_at"),
    Check("actual_kg>0 AND actual_kg<>'NaN'"),
    schema="forecasting",
)
