"""PostgreSQL test fixtures — with guard rails so tests can never touch real data.

The tests create, empty and DROP tables, so they only run when ALL of these hold:
  1. TEST_DATABASE_URL is set (environment variable, or backend/.env.test).
  2. Its database name ends with "_test".
  3. It is not the same database as DATABASE_URL in backend/.env.
If TEST_DATABASE_URL is missing, these tests are skipped. If a guard fails, the run aborts.
"""
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.db import build_engine, get_db
from app.main import create_app
from app.models import Base
from app.services.ingest import collect_rate_limiter, site_cache

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _normalise(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _same_database(a: str, b: str) -> bool:
    ua, ub = make_url(_normalise(a)), make_url(_normalise(b))
    host = lambda h: (h or "").replace("-pooler", "")  # noqa: E731 — pooled & direct hosts are the same DB
    return (host(ua.host), ua.database) == (host(ub.host), ub.database)


def _resolve_test_url() -> str | None:
    url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(BACKEND_DIR / ".env.test").get(
        "TEST_DATABASE_URL"
    )
    if not url:
        return None
    url = _normalise(url.strip())
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        pytest.exit("TEST_DATABASE_URL must be a PostgreSQL URL", returncode=2)
    if not (parsed.database or "").endswith("_test"):
        pytest.exit(
            f"Refusing to run: test database name must end with '_test' (got '{parsed.database}')",
            returncode=2,
        )
    app_url = dotenv_values(BACKEND_DIR / ".env").get("DATABASE_URL")
    if app_url and _same_database(url, app_url):
        pytest.exit("Refusing to run: TEST_DATABASE_URL points at the app database", returncode=2)
    return url


@pytest.fixture(scope="session")
def pg_engine() -> Iterator[Engine]:
    url = _resolve_test_url()
    if url is None:
        pytest.skip("TEST_DATABASE_URL not configured (see backend/.env.test.example)")
    engine = build_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def pg_factory(pg_engine: Engine) -> Iterator[sessionmaker[Session]]:
    with pg_engine.begin() as conn:  # every test starts from empty tables
        conn.execute(text("TRUNCATE events, visit_sessions, sites, users RESTART IDENTITY CASCADE"))
    site_cache.clear()
    collect_rate_limiter.clear()
    yield sessionmaker(bind=pg_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def pg_app(pg_factory: sessionmaker[Session]):
    application = create_app(frontend_dist=BACKEND_DIR / "tests" / "_no_frontend_build")

    def _get_db() -> Iterator[Session]:
        with pg_factory() as s:
            yield s

    application.dependency_overrides[get_db] = _get_db
    return application


@pytest.fixture()
def pg_client(pg_app) -> Iterator[TestClient]:
    with TestClient(pg_app, base_url="https://testserver") as c:
        yield c
