"""zLens FastAPI application entry point."""
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIST, get_settings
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


def _add_security_headers(app: FastAPI) -> None:
    hsts = get_settings().cookie_secure  # only in production (HTTPS)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if hsts:
            # Tell browsers to always use HTTPS for this host.
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built React dashboard from the same origin as the API.

    - /assets/*            -> hashed JS/CSS bundles
    - existing files       -> served as-is (favicon etc.)
    - any other GET path   -> index.html, so React Router handles /sites/123 etc.
    - /api/* never falls back to index.html (unknown API routes stay JSON 404s).
    """
    index = dist / "index.html"
    if not index.is_file():
        @app.get("/", include_in_schema=False)
        def root() -> dict[str, str]:
            return {"name": "zLens", "status": "running", "api_docs": "/docs"}

        log.info("Frontend build not found at %s; serving API only.", dist)
        return

    dist_root = dist.resolve()
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        if full_path:
            candidate = (dist_root / full_path).resolve()
            # Path-traversal guard: only files inside the build folder are served.
            if candidate.is_file() and candidate.is_relative_to(dist_root):
                return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def create_app(frontend_dist: Path = FRONTEND_DIST) -> FastAPI:
    app = FastAPI(title="zLens", version="0.1.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)  # smaller SDK + dashboard downloads
    _add_security_headers(app)
    app.include_router(health.router)
    app.include_router(collect.router)
    app.include_router(auth.router)
    app.include_router(sites.router)
    app.include_router(stats.router)
    _mount_frontend(app, frontend_dist)  # must be last: it has a catch-all route
    return app


app = create_app()
