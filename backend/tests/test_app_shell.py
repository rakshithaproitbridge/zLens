"""Stage A/C/E tests: timezone normalisation, dashboard serving, auth rate limit, headers."""
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_db
from app.main import create_app
from app.routers.stats import normalise_timezone
from tests.conftest import signup

# --------------------------------------------------------------------------- A: timezones


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Asia/Kolkata", "Asia/Kolkata"),
        ("Asia/Kolkata ", "Asia/Kolkata"),     # stray trailing space (Swagger copy-paste)
        ("  Asia/Kolkata", "Asia/Kolkata"),
        ("asia/kolkata", "Asia/Kolkata"),      # Linux is case-sensitive; we normalise
        ('"Asia/Kolkata"', "Asia/Kolkata"),    # quotes
        ("Asia/Calcutta", "Asia/Calcutta"),    # old alias still valid
        ("utc", "UTC"),
        ("UTC", "UTC"),
        ("america/new_york", "America/New_York"),
    ],
)
def test_normalise_timezone(raw, expected):
    assert normalise_timezone(raw) == expected


@pytest.mark.parametrize("raw", ["IST", "", "Mars/Olympus", "../../etc/passwd", "Asia/Kolkata;DROP"])
def test_normalise_timezone_rejects(raw):
    with pytest.raises(ValueError):
        normalise_timezone(raw)


@pytest.mark.parametrize(
    "path", ["summary", "timeseries", "breakdown?dimension=source", "pages", "scroll", "events"]
)
def test_every_stats_endpoint_gives_same_helpful_tz_error(client, path):
    signup(client)
    site_id = client.post("/api/sites", json={"name": "S", "domain": "s.com"}).json()["id"]
    sep = "&" if "?" in path else "?"
    r = client.get(f"/api/sites/{site_id}/stats/{path}{sep}tz=IST")
    assert r.status_code == 422
    assert r.json()["detail"] == "Unknown timezone 'IST'. Use an IANA name such as Asia/Kolkata or UTC."


# --------------------------------------------------------------------------- C: dashboard serving


@pytest.fixture()
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root>zLens dashboard</div>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log('app')")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    secret = tmp_path.parent / "outside-secret.txt"
    secret.write_text("TOP-SECRET")
    return tmp_path


@pytest.fixture()
def spa_client(dist: Path, session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    application = create_app(frontend_dist=dist)

    def _get_db() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    application.dependency_overrides[get_db] = _get_db
    with TestClient(application, base_url="https://testserver") as c:
        yield c


def test_root_and_client_routes_serve_index(spa_client):
    for path in ("/", "/login", "/sites", "/sites/0b7c4e1e-1111-2222-3333-444455556666/settings"):
        r = spa_client.get(path)
        assert r.status_code == 200, path
        assert "zLens dashboard" in r.text
        assert r.headers["cache-control"] == "no-cache"


def test_static_files_served(spa_client):
    assert spa_client.get("/assets/app-abc123.js").text == "console.log('app')"
    assert spa_client.get("/favicon.svg").text == "<svg/>"


def test_api_routes_still_work_and_unknown_api_is_json_404(spa_client):
    assert spa_client.get("/api/health").json() == {"status": "ok"}
    assert spa_client.get("/api/sites").status_code == 401  # not swallowed by the SPA
    r = spa_client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert "data-site-id" in spa_client.get("/zlens.js").text  # SDK unaffected
    assert spa_client.get("/docs").status_code == 200


@pytest.mark.parametrize(
    "path", ["/../outside-secret.txt", "/%2e%2e/outside-secret.txt", "/..%2foutside-secret.txt"]
)
def test_path_traversal_blocked(spa_client, path):
    r = spa_client.get(path)
    assert "TOP-SECRET" not in r.text


def test_api_only_mode_without_build(client):
    assert client.get("/").json()["status"] == "running"


# --------------------------------------------------------------------------- E: hardening


def test_login_rate_limited_after_10_attempts(client):
    codes = [
        client.post("/api/auth/login", json={"email": "x@example.com", "password": "wrong-pass"}).status_code
        for _ in range(12)
    ]
    assert codes[:10] == [401] * 10
    assert codes[10:] == [429, 429]


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["strict-transport-security"] == "max-age=31536000"  # COOKIE_SECURE=true in tests
