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
from app.private_access import HOST, private_origin
from app.profiles import router as profile_router

app = FastAPI(title="Trajectory", version="0.0.3", redoc_url=None)
hosts = ["127.0.0.1", "localhost"]
if HOST:
    hosts.append(HOST)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)


@app.middleware("http")
async def protect_dashboard(request: Request, call_next):
    origin = request.headers.get("origin")
    private = private_origin(request)
    if HOST and request.url.hostname == HOST and not private:
        return JSONResponse({"detail": "Host rejected"}, status_code=403)
    expected = private or f"{request.url.scheme}://{request.url.netloc}"
    write = request.method not in {"GET", "HEAD", "OPTIONS"}
    if (origin is not None or (private and write)) and origin != expected:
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
