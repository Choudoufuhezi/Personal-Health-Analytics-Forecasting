from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, text, update
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.db import Dataset, check_identity, engine
from app.schema_v1 import profiles

app = FastAPI(title="Trajectory", version="0.0.1", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        return JSONResponse({"detail": "Origin rejected"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError):
    return JSONResponse({"detail": "Database unavailable"}, status_code=503)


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


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/status")
def status():
    versions = {}
    for dataset in Dataset:
        with engine(dataset).connect() as conn:
            check_identity(conn, dataset)
            versions[dataset] = conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
    return {"status": "ok", "databases": versions}


def profile(dataset: Dataset, replacement: Profile | None = None) -> ProfileResponse:
    with engine(dataset).begin() as conn:
        check_identity(conn, dataset)
        owner = conn.execute(select(profiles.c.user_id)).scalar_one_or_none()
        if owner is None:
            raise HTTPException(503, "Profile missing")
        if replacement is not None:
            conn.execute(
                update(profiles)
                .where(profiles.c.user_id == owner)
                .values(**replacement.model_dump())
            )
        row = conn.execute(select(profiles).where(profiles.c.user_id == owner)).mappings().one()
        return ProfileResponse(dataset=dataset, **{k: row[k] for k in Profile.model_fields})


@app.get("/api/v1/profile")
def read_profile(dataset: Dataset = Dataset.demo) -> ProfileResponse:
    return profile(dataset)


@app.put("/api/v1/profile")
def replace_profile(data: Profile, dataset: Dataset) -> ProfileResponse:
    """Replace all fields. Omitted fields return to their defaults."""
    return profile(dataset, data)
