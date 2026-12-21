"""Initial owner-scoped tables and observation guards."""

from alembic import op
from sqlalchemy.schema import CreateSchema, DropSchema

from app.schema_v1 import metadata, schemas

revision = "0001"
down_revision = None


def upgrade() -> None:
    for schema in schemas:
        op.execute(CreateSchema(schema))
    metadata.create_all(op.get_bind())
    op.execute("""
    CREATE FUNCTION app.touch() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        NEW.updated_at = clock_timestamp();
        RETURN NEW;
    END $$""")
    op.execute("""
    CREATE FUNCTION app.immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'Append a revision instead of editing history' USING ERRCODE='23514';
    END $$""")
    for table in metadata.sorted_tables:
        if "updated_at" in table.c:
            op.execute(
                f"CREATE TRIGGER touch BEFORE UPDATE ON {table.fullname} FOR EACH ROW EXECUTE FUNCTION app.touch()"
            )
        elif table.name != "users":
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table.fullname} FOR EACH ROW EXECUTE FUNCTION app.immutable()"
            )
    op.execute("""
    CREATE FUNCTION app.check_observation() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        rid uuid;
        r raw.source_records;
        a app.activity_daily;
        b boolean;
        s boolean;
    BEGIN
        IF TG_TABLE_SCHEMA='raw' THEN rid := NEW.id;
        ELSE rid := NEW.record_id;
        END IF;
        SELECT * INTO STRICT r FROM raw.source_records WHERE id=rid;
        SELECT * INTO a FROM app.activity_daily WHERE record_id=rid;
        b := EXISTS(SELECT FROM app.body_measurements WHERE record_id=rid);
        s := EXISTS(SELECT FROM app.sleep_sessions WHERE record_id=rid);
        IF b <> (r.operation='upsert' AND r.kind='body')
           OR s <> (r.operation='upsert' AND r.kind='sleep')
           OR (a.record_id IS NOT NULL) <> (r.operation='upsert' AND r.kind='activity') THEN
            RAISE EXCEPTION 'Observation type mismatch' USING ERRCODE='23514';
        END IF;
        IF a.record_id IS NOT NULL AND (r.event_key <> to_char(a.local_date,'YYYY-MM-DD')
            OR a.active_seconds > extract(epoch FROM (
            ((a.local_date+1)::timestamp AT TIME ZONE r.zone) -
            (a.local_date::timestamp AT TIME ZONE r.zone)))) THEN
            RAISE EXCEPTION 'Invalid daily activity' USING ERRCODE='23514';
        END IF;
        IF r.revision>1 AND NOT EXISTS (
            SELECT FROM raw.source_records WHERE source_id=r.source_id AND user_id=r.user_id
            AND kind=r.kind AND event_key=r.event_key AND revision=r.revision-1
        ) THEN
            RAISE EXCEPTION 'Missing previous revision' USING ERRCODE='23514';
        END IF;
        RETURN NULL;
    END $$""")
    for name in (
        "raw.source_records",
        "app.body_measurements",
        "app.sleep_sessions",
        "app.activity_daily",
    ):
        op.execute(
            f"CREATE CONSTRAINT TRIGGER observation AFTER INSERT ON {name} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_observation()"
        )


def downgrade() -> None:
    metadata.drop_all(op.get_bind())
    for fn in ("check_observation", "immutable", "touch"):
        op.execute(f"DROP FUNCTION app.{fn}()")
    for schema in reversed(schemas):
        op.execute(DropSchema(schema))
