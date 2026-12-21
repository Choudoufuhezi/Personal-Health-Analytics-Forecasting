import pytest

from app.db import Dataset, engine


@pytest.fixture
def db():
    """Rollback every test, including writes made through the profile routes."""
    with engine(Dataset.demo).connect() as conn:
        with conn.begin() as transaction:
            yield conn
            transaction.rollback()
