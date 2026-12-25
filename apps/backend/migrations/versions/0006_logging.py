"""Keep confirmations tied to the reviewed set of meal revisions."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        create table app.meal_day_reviews (
            id bigint generated always as identity primary key,
            user_id uuid not null references app.users(id),
            local_date date not null,
            meal_ids uuid[] not null check (cardinality(meal_ids) > 0),
            complete boolean not null,
            created_at timestamptz not null default clock_timestamp()
        )
    """)
    op.execute("create index on app.meal_day_reviews(user_id, local_date, id desc)")


def downgrade() -> None:
    op.execute("drop table app.meal_day_reviews")
