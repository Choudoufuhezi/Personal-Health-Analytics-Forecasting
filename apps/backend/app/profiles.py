"""Read and replace the single local profile in the selected database."""

from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Connection, select, update

from app.db import Dataset, check_identity, engine
from app.schema_v1 import profiles

router = APIRouter()


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str = "America/Vancouver"
    height_cm: Decimal | None = Field(default=None, gt=0, max_digits=6, decimal_places=2)
    hide_weight: bool = False

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown IANA timezone") from exc
        return value


class ProfileResponse(Profile):
    dataset: Dataset


def local_owner(conn: Connection) -> UUID:
    # Refuse ambiguous ownership if a second profile is ever added.
    owner = conn.execute(select(profiles.c.user_id)).scalar_one_or_none()
    if owner is None:
        raise HTTPException(503, "Profile missing")
    return owner


PROFILE_COLUMNS = [profiles.c[name] for name in Profile.model_fields]


@router.get("/api/v1/profile")
def read_profile(dataset: Dataset = Dataset.demo) -> ProfileResponse:
    with engine(dataset).connect() as conn:
        check_identity(conn, dataset)
        statement = select(*PROFILE_COLUMNS).where(profiles.c.user_id == local_owner(conn))
        saved = conn.execute(statement).mappings().one()
        return ProfileResponse(dataset=dataset, **saved)


@router.put("/api/v1/profile")
def replace_profile(data: Profile, dataset: Dataset) -> ProfileResponse:
    """Replace all fields. Omitted fields return to their defaults."""
    with engine(dataset).begin() as conn:
        check_identity(conn, dataset)
        statement = (
            update(profiles)
            .where(profiles.c.user_id == local_owner(conn))
            .values(**data.model_dump())
            .returning(*PROFILE_COLUMNS)
        )
        saved = conn.execute(statement).mappings().one()
        return ProfileResponse(dataset=dataset, **saved)
