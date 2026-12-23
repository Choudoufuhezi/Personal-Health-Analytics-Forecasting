"""Store confirmed meals as complete immutable revisions."""

from alembic import op

revision = "0004"
down_revision = "0003"

TABLES = ("app.meals", "app.meal_items", "raw.ai_estimations")


def record_kinds(include_meals: bool) -> None:
    kinds = "'body','activity','sleep','nutrition'"
    if include_meals:
        kinds += ",'meal'"
    op.execute("ALTER TABLE raw.source_records DROP CONSTRAINT valid_record_kind")
    op.execute(f"""
        ALTER TABLE raw.source_records ADD CONSTRAINT valid_record_kind CHECK (
            revision >= 1 AND kind IN ({kinds}) AND quality IN ('accepted','suspect')
        )
    """)


def upgrade() -> None:
    record_kinds(True)
    op.execute("""
        CREATE TABLE app.meals (
            record_id uuid PRIMARY KEY,
            user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            consumed_at timestamptz NOT NULL CHECK (isfinite(consumed_at)),
            local_date date NOT NULL,
            meal_type text NOT NULL CHECK (
                meal_type IN ('breakfast','lunch','dinner','snack','other')
            ),
            item_count integer NOT NULL CHECK (item_count > 0),
            has_ai boolean NOT NULL DEFAULT false,
            UNIQUE (user_id, record_id),
            FOREIGN KEY (user_id, record_id) REFERENCES raw.source_records(user_id, id)
        )
    """)
    op.execute("CREATE INDEX meals_by_day ON app.meals (user_id, local_date, consumed_at)")
    op.execute("""
        CREATE TABLE raw.ai_estimations (
            record_id uuid PRIMARY KEY,
            user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            provider text NOT NULL CHECK (btrim(provider) <> ''),
            model text NOT NULL CHECK (btrim(model) <> ''),
            model_version text,
            estimated_at timestamptz NOT NULL CHECK (isfinite(estimated_at)),
            analysis jsonb NOT NULL CHECK (
                jsonb_typeof(analysis) = 'object'
                AND analysis ?& ARRAY['items','uncertainties']
                AND jsonb_typeof(analysis->'items') = 'array'
                AND jsonb_typeof(analysis->'uncertainties') = 'array'
            ),
            FOREIGN KEY (user_id, record_id) REFERENCES app.meals(user_id, record_id)
        )
    """)
    op.execute("""
        CREATE TABLE app.meal_items (
            record_id uuid NOT NULL,
            user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            position integer NOT NULL CHECK (position > 0),
            food_name text NOT NULL CHECK (btrim(food_name) <> ''),
            confirmed_weight_g numeric(7,2) NOT NULL CHECK (confirmed_weight_g BETWEEN 0.01 AND 10000),
            fdc_id bigint CHECK (fdc_id > 0),
            retrieved_at timestamptz CHECK (isfinite(retrieved_at)),
            suggestion_index integer CHECK (suggestion_index >= 0),
            energy_kcal_100g numeric(12,6),
            protein_g_100g numeric(12,6),
            carbohydrate_g_100g numeric(12,6),
            fat_g_100g numeric(12,6),
            PRIMARY KEY (record_id, position),
            UNIQUE (record_id, suggestion_index),
            FOREIGN KEY (user_id, record_id) REFERENCES app.meals(user_id, record_id),
            CHECK ((fdc_id IS NULL) = (retrieved_at IS NULL)),
            CHECK (num_nonnulls(energy_kcal_100g, protein_g_100g, carbohydrate_g_100g, fat_g_100g) > 0)
        )
    """)
    for nutrient in ("energy_kcal", "protein_g", "carbohydrate_g", "fat_g"):
        op.execute(f"""
            ALTER TABLE app.meal_items
            ADD CHECK ({nutrient}_100g >= 0 AND {nutrient}_100g <> 'NaN'),
            ADD COLUMN {nutrient} numeric GENERATED ALWAYS AS
                ({nutrient}_100g * confirmed_weight_g / 100) STORED
        """)
    for table in TABLES:
        op.execute(f"""
            CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION app.immutable()
        """)
    install_checks()


def install_checks() -> None:
    # Every insert path checks the final snapshot, including attempts to add children later.
    op.execute("""
        CREATE FUNCTION app.check_meal() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            rid uuid;
            r raw.source_records;
            meal app.meals;
            n integer;
            last_position integer;
            last_suggestion integer;
            suggestions integer;
        BEGIN
            IF TG_TABLE_NAME = 'source_records' THEN rid := NEW.id;
            ELSE rid := NEW.record_id;
            END IF;
            SELECT * INTO STRICT r FROM raw.source_records WHERE id = rid;
            SELECT * INTO meal FROM app.meals WHERE record_id = rid;
            IF r.kind <> 'meal' OR (r.revision = 1 AND
                (r.event_key <> r.id::text OR r.operation <> 'upsert'))
                OR (meal.record_id IS NOT NULL) <> (r.operation = 'upsert') THEN
                RAISE EXCEPTION 'Invalid meal revision' USING ERRCODE='23514';
            END IF;
            IF r.operation = 'delete' THEN RETURN NULL; END IF;

            IF (meal.consumed_at AT TIME ZONE r.zone)::date <> meal.local_date THEN
                RAISE EXCEPTION 'Incorrect meal date' USING ERRCODE='23514';
            END IF;
            SELECT count(*), max(position), max(suggestion_index)
                INTO n, last_position, last_suggestion
                FROM app.meal_items WHERE record_id = rid;
            IF n <> meal.item_count OR last_position <> n THEN
                RAISE EXCEPTION 'Incomplete meal items' USING ERRCODE='23514';
            END IF;

            SELECT jsonb_array_length(analysis->'items') INTO suggestions
                FROM raw.ai_estimations WHERE record_id = rid;
            IF meal.has_ai <> (suggestions IS NOT NULL)
                OR last_suggestion >= coalesce(suggestions, 0) THEN
                RAISE EXCEPTION 'Invalid meal estimation' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$
    """)
    for table in ("raw.source_records", *TABLES):
        condition = "WHEN (NEW.kind = 'meal')" if table == "raw.source_records" else ""
        op.execute(f"""
            CREATE CONSTRAINT TRIGGER meal_snapshot AFTER INSERT ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW {condition}
            EXECUTE FUNCTION app.check_meal()
        """)


def downgrade() -> None:
    # Restoring the previous check first refuses downgrade even for deleted meal history.
    record_kinds(False)
    op.execute("DROP TRIGGER meal_snapshot ON raw.source_records")
    for table in reversed(TABLES):
        op.execute(f"DROP TRIGGER meal_snapshot ON {table}")
    op.execute("DROP FUNCTION app.check_meal()")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
