"""Coalesce committed changes and enforce one scheduled model per local date."""

from alembic import op

revision = "0009"
down_revision = "0008"

EVENTS = {
    "raw.source_records": "INSERT",
    "app.meal_day_reviews": "INSERT",
    "app.user_profiles": "UPDATE OF timezone, hide_weight",
}


def upgrade() -> None:
    op.execute("""
        CREATE UNIQUE INDEX uq_scheduled_forecast ON forecasting.forecast_runs
            (user_id, (specification ->> 'scheduled_on'), model_version)
            WHERE mode = 'live' AND specification ? 'scheduled_on'
    """)
    op.execute("""
        CREATE TABLE forecasting.changes (
            user_id uuid PRIMARY KEY REFERENCES app.users(id),
            revision bigint NOT NULL,
            weight_revision bigint NOT NULL
        )
    """)
    op.execute("""
        CREATE FUNCTION forecasting.signal_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE weight_changed boolean := false;
        BEGIN
            IF TG_TABLE_NAME = 'source_records' THEN
                weight_changed := NEW.kind = 'body';
            END IF;
            INSERT INTO forecasting.changes AS c (user_id, revision, weight_revision)
            VALUES (NEW.user_id, 1, weight_changed::integer)
            ON CONFLICT (user_id) DO UPDATE SET
                revision = c.revision + 1,
                weight_revision = c.weight_revision + excluded.weight_revision;
            RETURN NEW;
        END $$
    """)
    for table, event in EVENTS.items():
        op.execute(f"""
            CREATE TRIGGER forecast_change AFTER {event} ON {table}
            FOR EACH ROW EXECUTE FUNCTION forecasting.signal_change()
        """)


def downgrade() -> None:
    for table in EVENTS:
        op.execute(f"DROP TRIGGER forecast_change ON {table}")
    op.execute("DROP FUNCTION forecasting.signal_change()")
    op.execute("DROP TABLE forecasting.changes")
    op.execute("DROP INDEX forecasting.uq_scheduled_forecast")
