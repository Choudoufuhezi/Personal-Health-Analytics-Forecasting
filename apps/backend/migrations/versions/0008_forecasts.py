"""Allow fortnight forecasts and deduplicate unchanged live snapshots per owner."""

from alembic import op

revision = "0008"
down_revision = "0007"


def set_horizons(days: str) -> None:
    op.execute(f"""
        ALTER TABLE forecasting.forecast_points
        DROP CONSTRAINT forecast_points_check,
        ADD CONSTRAINT forecast_points_check CHECK (
            horizon_days IN ({days}) AND predicted_kg > 0 AND predicted_kg <> 'NaN'
        )
    """)


def upgrade() -> None:
    set_horizons("7,14,30,90,180")
    op.execute("""
        CREATE UNIQUE INDEX uq_live_forecast_snapshot ON forecasting.forecast_runs
        (user_id, (specification ->> 'save_key')) WHERE mode = 'live'
    """)


def downgrade() -> None:
    # Existing 14-day points block downgrade rather than losing saved observations.
    set_horizons("7,30,90,180")
    op.execute("DROP INDEX forecasting.uq_live_forecast_snapshot")
