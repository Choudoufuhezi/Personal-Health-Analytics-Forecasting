"""Track Google weight reads independently of activity and sleep."""

from alembic import op

revision = "0005"
down_revision = "0004"


def set_streams(streams: str) -> None:
    op.execute("ALTER TABLE app.google_sync_state DROP CONSTRAINT google_sync_state_stream_check")
    op.execute(f"""
        ALTER TABLE app.google_sync_state ADD CONSTRAINT google_sync_state_stream_check
        CHECK (stream IN ({streams}))
    """)


def upgrade() -> None:
    set_streams("'activity', 'sleep', 'weight'")


def downgrade() -> None:
    # Refuse a downgrade while it would invalidate a saved weight checkpoint.
    set_streams("'activity', 'sleep'")
