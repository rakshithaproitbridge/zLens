"""Test setup: an isolated in-memory SQLite database per test.

Environment variables are set BEFORE the app is imported, so tests never read
backend/.env and never touch the real Neon database.
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["COOKIE_SECURE"] = "true"
os.environ["REVIEWER_EMAIL"] = ""
os.environ["REVIEWER_PASSWORD"] = ""

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import db as app_db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.routers.auth import auth_rate_limiter  # noqa: E402
from app.routers.sites import demo_rate_limiter  # noqa: E402

get_settings.cache_clear()


@pytest.fixture()
def session_factory(monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # SQLite needs this for ON DELETE CASCADE
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(app_db, "SessionLocal", factory)
    yield factory
    engine.dispose()


NO_FRONTEND = Path(__file__).parent / "_no_frontend_build"


@pytest.fixture(autouse=True)
def _reset_auth_limiter():
    auth_rate_limiter.clear()
    demo_rate_limiter.clear()
    yield
    auth_rate_limiter.clear()
    demo_rate_limiter.clear()


@pytest.fixture()
def app(session_factory: sessionmaker[Session]):
    application = create_app(frontend_dist=NO_FRONTEND)

    def _get_db() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    application.dependency_overrides[get_db] = _get_db
    return application


def make_client(app) -> TestClient:
    # https base URL so the Secure login cookie is sent back, like in production.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with make_client(app) as c:
        yield c


def signup(client: TestClient, email: str = "owner@example.com", password: str = "s3cret-pass"):
    r = client.post("/api/auth/signup", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()
