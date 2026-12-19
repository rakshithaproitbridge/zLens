from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text

from app.deps import DbSession

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check for Render and the uptime pinger.

    Deliberately does NOT touch the database: Render calls this every few seconds,
    and a DB query each time would keep Neon's free compute awake 24/7.
    """
    return {"status": "ok"}


@router.get("/health/db")
def health_db(db: DbSession) -> dict[str, str]:
    """Manual readiness check: confirms the database is reachable."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable")
    return {"status": "ok", "database": "ok"}
