import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import analytics, auth, datasets, jobs, pipelines, processing, sources, workspaces
from app.core.config import settings
from app.core.db import engine
from app.core.middleware import RequestLimits
from app.engines.tabular import DataError
from app.workers.database import DatabaseWorker

logger = logging.getLogger(__name__)
config = settings()


@asynccontextmanager
async def lifespan(application):
    worker = DatabaseWorker(config.database_job_timeout_seconds) if config.queue_mode == "database" else None
    application.state.database_worker = worker
    if worker:
        worker.start()
    try:
        yield
    finally:
        if worker:
            worker.close()


app = FastAPI(
    lifespan=lifespan,
    title="DataForge API", version="1.0.0",
    description="Workspace-scoped ETL. Authenticate with a bearer access token or a scoped X-API-Key.",
    docs_url="/api/docs", redoc_url="/api/redoc", openapi_url="/api/openapi.json",
)
app.add_middleware(RequestLimits)
app.add_middleware(
    CORSMiddleware, allow_origins=config.allowed_origins, allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-DataForge-Client"],
    expose_headers=["Content-Disposition"],
)

for router in (auth.router, workspaces.router, datasets.router, processing.router, pipelines.router, jobs.router, sources.router, analytics.router):
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def request_error(_request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": [
        {"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in exc.errors()
    ]}, status_code=422)


@app.exception_handler(DataError)
async def data_error(_request: Request, exc: DataError):
    return JSONResponse({"detail": str(exc)}, status_code=422)

@app.exception_handler(Exception)
async def server_error(_request: Request, exc: Exception):
    logger.error("Unhandled request error (%s)", type(exc).__name__)
    return JSONResponse({"detail": "An internal error occurred"}, status_code=500)


@app.get("/health", tags=["System"])
@app.get("/api/health", include_in_schema=False)
def health(request: Request):
    try:
        with engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        database = "ok"
    except SQLAlchemyError:
        database = "unavailable"
    if config.queue_mode == "database":
        runner = getattr(request.app.state, "database_worker", None)
        worker = "ok" if runner and runner.alive else "unavailable"
    elif config.app_env == "test":
        worker = "inline"
    else:
        try:
            with Redis.from_url(config.redis_url, socket_connect_timeout=1, socket_timeout=1) as redis:
                worker = "ok" if redis.exists("dataforge:worker:heartbeat") else "unavailable"
        except RedisError:
            worker = "unavailable"
    status = 200 if database == "ok" else 503
    return JSONResponse({"status": "ok" if status == 200 else "unavailable",
                         "database": database, "worker": worker, "queue_mode": config.queue_mode}, status_code=status)
