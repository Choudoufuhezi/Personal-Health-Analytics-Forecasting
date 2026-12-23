from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.analytics import router as analytics_router
from app.db import Dataset, check_identity, engine
from app.fitbit_sync import router as fitbit_router
from app.google_auth import router as google_router
from app.google_auth import session_owner
from app.meals.analysis import router as analysis_router
from app.meals.routes import router as meals_router
from app.measurements.routes import router as measurements_router
from app.nutrition import router as nutrition_router
from app.profiles import router as profile_router

app = FastAPI(title="Trajectory", version="0.0.3", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        return JSONResponse({"detail": "Origin rejected"}, status_code=403)
    if "personal" in request.query_params.getlist("dataset") and not session_owner(request):
        return JSONResponse(
            {"detail": "Google sign-in required"},
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError):
    return JSONResponse({"detail": "Database unavailable"}, status_code=503)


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


app.include_router(google_router)
app.include_router(fitbit_router)
app.include_router(profile_router)
app.include_router(measurements_router)
app.include_router(nutrition_router)
app.include_router(analysis_router)
app.include_router(meals_router)
app.include_router(analytics_router)
