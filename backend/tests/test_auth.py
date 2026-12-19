from app.config import get_settings
from app.models import User
from app.services.bootstrap import ensure_reviewer_account
from app.services.security import verify_password
from tests.conftest import signup


def test_signup_sets_httponly_cookie_and_me_works(client):
    user = signup(client, "Alice@Example.com")
    assert user["email"] == "alice@example.com"  # normalised to lowercase

    cookie_header = client.cookies.jar
    assert any(c.name == get_settings().cookie_name for c in cookie_header)

    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["email"] == "alice@example.com"


def test_signup_cookie_flags(client):
    r = client.post("/api/auth/signup", json={"email": "a@example.com", "password": "password1"})
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "secure" in set_cookie
    assert "samesite=lax" in set_cookie


def test_password_is_hashed_not_stored(client, session_factory):
    signup(client, "b@example.com", "plain-password")
    with session_factory() as db:
        user = db.query(User).one()
        assert user.password_hash != "plain-password"
        assert user.password_hash.startswith("$2")  # bcrypt format


def test_duplicate_email_rejected(client):
    signup(client, "dup@example.com")
    r = client.post("/api/auth/signup", json={"email": "DUP@example.com", "password": "password1"})
    assert r.status_code == 409


def test_signup_validation(client):
    assert client.post("/api/auth/signup", json={"email": "not-an-email", "password": "password1"}).status_code == 422
    assert client.post("/api/auth/signup", json={"email": "c@example.com", "password": "short"}).status_code == 422


def test_login_and_wrong_password_same_message(client):
    signup(client, "d@example.com", "correct-horse")
    client.cookies.clear()

    wrong_pw = client.post("/api/auth/login", json={"email": "d@example.com", "password": "nope-nope"})
    unknown = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope-nope"})
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json() == unknown.json()

    ok = client.post("/api/auth/login", json={"email": "D@example.com", "password": "correct-horse"})
    assert ok.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_logout_clears_session(client):
    signup(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_me_requires_auth_and_rejects_forged_token(client):
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set(get_settings().cookie_name, "forged.token.value", domain="testserver")
    assert client.get("/api/auth/me").status_code == 401


def test_reviewer_bootstrap_creates_and_rotates(session_factory, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "reviewer_email", "Reviewer@zlens-demo.com")
    monkeypatch.setattr(settings, "reviewer_password", "first-password")
    with session_factory() as db:
        user = ensure_reviewer_account(db)
        assert user is not None and user.email == "reviewer@zlens-demo.com"
        assert verify_password("first-password", user.password_hash)

    monkeypatch.setattr(settings, "reviewer_password", "second-password")
    with session_factory() as db:
        user = ensure_reviewer_account(db)
        assert verify_password("second-password", user.password_hash)
        assert db.query(User).count() == 1  # updated, not duplicated


def test_reviewer_bootstrap_skipped_when_not_configured(session_factory):
    with session_factory() as db:
        assert ensure_reviewer_account(db) is None
        assert db.query(User).count() == 0
