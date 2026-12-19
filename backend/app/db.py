"""Database engine and session handling."""
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def build_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # Used only by the test-suite.
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(
        url,
        # Neon suspends idle compute; verify a pooled connection is alive before using it.
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
        # Neon's pooled endpoint runs PgBouncer in transaction mode, where server-side
        # prepared statements can break. psycopg 3 auto-prepares after 5 runs; disable it.
        connect_args={"prepare_threshold": None},
    )


engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one DB session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
