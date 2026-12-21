import os
from enum import StrEnum
from functools import cache

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.engine import Connection


class Dataset(StrEnum):
    demo = "demo"
    personal = "personal"


@cache
def engine(dataset: Dataset) -> Engine:
    name = f"trajectory_{dataset.value}"
    url = URL.create(
        "postgresql+psycopg",
        username=name,
        database=name,
        host="db",
        password=os.environ[f"{dataset.value.upper()}_PASSWORD"],
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": "-c timezone=UTC"},
    )


def check_identity(conn: Connection, dataset: Dataset) -> None:
    expected = f"trajectory_{dataset.value}"
    if conn.execute(text("SELECT current_database(), current_user")).one() != (expected, expected):
        raise RuntimeError("Unexpected database or role")
