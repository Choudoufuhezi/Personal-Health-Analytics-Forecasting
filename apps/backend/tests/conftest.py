from contextlib import nullcontext

import pytest
from httpx import ASGITransport, AsyncClient

from app import analytics, main, profiles
from app.db import Dataset, engine
from app.measurements import routes


@pytest.fixture
def db():
    """Rollback every test, including writes made through the profile routes."""
    with engine(Dataset.demo).connect() as conn:
        with conn.begin() as transaction:
            yield conn
            transaction.rollback()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(db, monkeypatch):
    class TestStore:
        def connect(self):
            return nullcontext(db)

        begin = connect

    monkeypatch.setattr(profiles, "engine", lambda dataset: TestStore())
    monkeypatch.setattr(routes, "engine", lambda dataset: TestStore())
    monkeypatch.setattr(analytics, "engine", lambda dataset: TestStore())
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://localhost"
    ) as session:
        yield session
