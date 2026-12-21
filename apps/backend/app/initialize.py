"""Migrate both stores and provision the initial local profile."""

import argparse
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app.db import Dataset, check_identity, engine
from app.schema_v1 import profiles, users
from app.seed import seed_demo


def migrate(dataset: Dataset) -> None:
    config = Config("alembic.ini")
    config.cmd_opts = argparse.Namespace(x=[f"dataset={dataset.value}"])
    command.upgrade(config, "head")


def provision_local_user(dataset: Dataset) -> UUID:
    with engine(dataset).begin() as conn:
        check_identity(conn, dataset)
        # Serialize profile creation when two startup commands overlap.
        conn.execute(text("SELECT pg_advisory_xact_lock(619001)"))
        owner = conn.scalar(select(users.c.id))
        if owner is None:
            owner = uuid4()
            conn.execute(users.insert().values(id=owner))
            conn.execute(profiles.insert().values(user_id=owner))
        return owner


def main() -> None:
    for dataset in Dataset:
        migrate(dataset)
        owner = provision_local_user(dataset)
        if dataset == Dataset.demo:
            with engine(dataset).begin() as conn:
                seed_demo(conn, owner)
        print(f"{dataset.value}: ready")


if __name__ == "__main__":
    main()
