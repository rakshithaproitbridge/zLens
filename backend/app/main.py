"""zLens FastAPI application entry point."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from app.db import SessionLocal
from app.routers import auth, collect, health, sites, stats
from app.services.bootstrap import ensure_reviewer_account

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("zlens")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Tables are created by Alembic migrations (not here). Startup only seeds the reviewer.
    try:
        with SessionLocal() as db:
            ensure_reviewer_account(db)
    except Exception:  # never let an optional bootstrap step stop the server
        log.exception("Reviewer bootstrap failed")
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="zLens", version="0.1.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)  # smaller SDK + dashboard downloads
    app.include_router(health.router)
    app.include_router(collect.router)
    app.include_router(auth.router)
    app.include_router(sites.router)
    app.include_router(stats.router)

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        # Replaced by the React dashboard once the frontend is built.
        return {"name": "zLens", "status": "running", "api_docs": "/docs"}

    return app


app = create_app()
