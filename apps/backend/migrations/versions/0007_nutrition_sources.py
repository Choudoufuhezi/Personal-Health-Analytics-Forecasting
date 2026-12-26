"""Keep nutrition provenance independent of meal photo recognition."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE app.meal_items
        ADD COLUMN ai_nutrition jsonb,
        ADD COLUMN nutrition_source text GENERATED ALWAYS AS (
            CASE WHEN fdc_id IS NOT NULL THEN 'usda'
                 WHEN ai_nutrition IS NOT NULL THEN 'ai_estimated'
                 ELSE 'manual' END
        ) STORED,
        ADD CONSTRAINT confirmed_ai_nutrition CHECK (
            ai_nutrition IS NULL OR (
                fdc_id IS NULL AND jsonb_typeof(ai_nutrition) = 'object'
                AND ai_nutrition ?& ARRAY['provider','model','estimated_at','assumptions']
                AND ai_nutrition @> '{"confirmed": true}'::jsonb
                AND num_nonnulls(energy_kcal_100g, protein_g_100g,
                                 carbohydrate_g_100g, fat_g_100g) = 4
                AND energy_kcal_100g <= 900
                AND protein_g_100g + carbohydrate_g_100g + fat_g_100g <= 100
            )
        )
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM app.meal_items WHERE ai_nutrition IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot discard AI nutrition provenance';
            END IF;
        END $$
    """)
    op.execute("ALTER TABLE app.meal_items DROP COLUMN nutrition_source, DROP COLUMN ai_nutrition")
