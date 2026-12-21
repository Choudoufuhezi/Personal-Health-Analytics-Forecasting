"""Append-only daily nutrition alongside the existing observation streams."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # PostgreSQL named the two table-level checks in 0001 in declaration order.
    op.execute("ALTER TABLE raw.source_records DROP CONSTRAINT source_records_check")
    op.execute("""
        ALTER TABLE raw.source_records ADD CONSTRAINT valid_record_kind CHECK (
            revision >= 1 AND kind IN ('body','activity','sleep','nutrition')
            AND quality IN ('accepted','suspect')
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX nutrition_day_revision
        ON raw.source_records (user_id, event_key, revision) WHERE kind = 'nutrition'
    """)
    op.execute("""
        CREATE TABLE app.nutrition_daily (
            record_id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES app.users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            local_date date NOT NULL,
            energy_intake_kcal numeric(10,2),
            protein_g numeric(10,2),
            carbohydrate_g numeric(10,2),
            fat_g numeric(10,2),
            reported_expenditure_kcal numeric(10,2),
            UNIQUE (user_id, record_id),
            FOREIGN KEY (user_id, record_id) REFERENCES raw.source_records(user_id, id),
            CHECK (num_nonnulls(energy_intake_kcal, protein_g, carbohydrate_g, fat_g,
                                reported_expenditure_kcal) > 0)
        )
    """)
    for column in (
        "energy_intake_kcal",
        "protein_g",
        "carbohydrate_g",
        "fat_g",
        "reported_expenditure_kcal",
    ):
        op.execute(f"""
            ALTER TABLE app.nutrition_daily
            ADD CHECK ({column} >= 0 AND {column} <> 'NaN')
        """)
    op.execute("CREATE INDEX ix_nutrition_daily_time ON app.nutrition_daily (user_id, local_date)")
    op.execute("""
        CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON app.nutrition_daily
        FOR EACH ROW EXECUTE FUNCTION app.immutable()
    """)
    # The original observation trigger still enforces revision continuity and all v1 types.
    op.execute("""
        CREATE FUNCTION app.check_nutrition() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            rid uuid;
            r raw.source_records;
            day date;
        BEGIN
            IF TG_TABLE_SCHEMA = 'raw' THEN rid := NEW.id;
            ELSE rid := NEW.record_id;
            END IF;
            SELECT * INTO STRICT r FROM raw.source_records WHERE id = rid;
            SELECT local_date INTO day FROM app.nutrition_daily WHERE record_id = rid;
            IF (day IS NOT NULL) <> (r.kind = 'nutrition' AND r.operation = 'upsert')
               OR (day IS NOT NULL AND r.event_key <> to_char(day, 'YYYY-MM-DD')) THEN
                RAISE EXCEPTION 'Invalid daily nutrition' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$
    """)
    for table in ("raw.source_records", "app.nutrition_daily"):
        condition = "WHEN (NEW.kind = 'nutrition')" if table.startswith("raw") else ""
        op.execute(f"""
            CREATE CONSTRAINT TRIGGER nutrition AFTER INSERT ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW {condition}
            EXECUTE FUNCTION app.check_nutrition()
        """)


def downgrade() -> None:
    # Validate before dropping anything. Never discard recorded nutrition history.
    op.execute("""
        ALTER TABLE raw.source_records ADD CONSTRAINT source_records_check CHECK (
            revision >= 1 AND kind IN ('body','activity','sleep')
            AND quality IN ('accepted','suspect')
        )
    """)
    op.execute("ALTER TABLE raw.source_records DROP CONSTRAINT valid_record_kind")
    op.execute("DROP TRIGGER nutrition ON raw.source_records")
    op.execute("DROP INDEX raw.nutrition_day_revision")
    op.execute("DROP TABLE app.nutrition_daily")
    op.execute("DROP FUNCTION app.check_nutrition()")
