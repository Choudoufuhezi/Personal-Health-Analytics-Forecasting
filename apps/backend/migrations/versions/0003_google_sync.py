"""Enable Google Health sources and track complete reads by stream."""

from alembic import op

revision = "0003"
down_revision = "0002"


def source_check(kinds: str) -> None:
    op.execute("ALTER TABLE app.data_sources DROP CONSTRAINT data_sources_check")
    op.execute(f"""
        ALTER TABLE app.data_sources ADD CONSTRAINT data_sources_check CHECK (
            kind IN ({kinds}) AND priority >= 0 AND btrim(source_key) <> '' AND btrim(label) <> ''
        )
    """)


def upgrade() -> None:
    source_check("'manual','csv','synthetic','google_health'")
    op.execute("""
        CREATE TABLE app.google_sync_state (
            user_id uuid NOT NULL,
            source_id uuid NOT NULL,
            stream text NOT NULL CHECK (stream IN ('activity', 'sleep')),
            account_digest text NOT NULL,
            start_date date NOT NULL,
            end_exclusive date NOT NULL CHECK (end_exclusive > start_date),
            run_id uuid NOT NULL,
            PRIMARY KEY (user_id, source_id, stream),
            FOREIGN KEY (user_id,source_id,run_id)
                REFERENCES raw.ingestion_runs(user_id,source_id,id)
        )
    """)


def downgrade() -> None:
    # Refuse to drop checkpoints while Google source history still exists.
    source_check("'manual','csv','synthetic'")
    op.execute("DROP TABLE app.google_sync_state")
