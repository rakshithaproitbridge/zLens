import uuid

import pytest

from app.models import Event, Site, VisitSession
from app.services.sites import normalise_domain
from tests.conftest import make_client, signup


def create_site(client, name="My Shop", domain="https://www.Shop.Example.com/home"):
    r = client.post("/api/sites", json={"name": name, "domain": domain})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_site_returns_tracking_id_and_snippet(client):
    signup(client)
    site = create_site(client)
    assert site["domain"] == "shop.example.com"
    assert site["tracking_id"].startswith("zl_") and len(site["tracking_id"]) == 15
    assert site["is_demo"] is False
    assert site["last_event_at"] is None
    assert f'data-site-id="{site["tracking_id"]}"' in site["snippet"]
    assert "https://testserver/zlens.js" in site["snippet"]


def test_each_site_gets_unique_tracking_id(client):
    signup(client)
    ids = {create_site(client, name=f"S{i}", domain=f"s{i}.example.com")["tracking_id"] for i in range(10)}
    assert len(ids) == 10


def test_list_only_own_sites(app):
    with make_client(app) as alice, make_client(app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        create_site(alice, "Alice 1", "a1.com")
        create_site(alice, "Alice 2", "a2.com")
        create_site(bob, "Bob 1", "b1.com")

        assert [s["name"] for s in alice.get("/api/sites").json()] == ["Alice 1", "Alice 2"]
        assert [s["name"] for s in bob.get("/api/sites").json()] == ["Bob 1"]


def test_tenant_isolation_other_users_site_is_404(app):
    """User B must not read, edit or delete user A's site, even with the exact id."""
    with make_client(app) as alice, make_client(app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        site_id = create_site(alice)["id"]

        assert bob.get(f"/api/sites/{site_id}").status_code == 404
        assert bob.patch(f"/api/sites/{site_id}", json={"name": "hacked"}).status_code == 404
        assert bob.delete(f"/api/sites/{site_id}").status_code == 404

        # Alice's site is untouched.
        r = alice.get(f"/api/sites/{site_id}")
        assert r.status_code == 200 and r.json()["name"] == "My Shop"


def test_sites_require_login(client):
    assert client.get("/api/sites").status_code == 401
    assert client.post("/api/sites", json={"name": "x", "domain": "x.com"}).status_code == 401


def test_unknown_or_malformed_site_id(client):
    signup(client)
    assert client.get(f"/api/sites/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/sites/not-a-uuid").status_code == 422


def test_update_site_keeps_tracking_id(client):
    signup(client)
    site = create_site(client)
    r = client.patch(f"/api/sites/{site['id']}", json={"domain": "new-domain.io"})
    assert r.status_code == 200
    assert r.json()["domain"] == "new-domain.io"
    assert r.json()["tracking_id"] == site["tracking_id"]
    assert r.json()["name"] == "My Shop"


def test_create_site_validation(client):
    signup(client)
    assert client.post("/api/sites", json={"name": "  ", "domain": "ok.com"}).status_code == 422
    assert client.post("/api/sites", json={"name": "x", "domain": "not a domain"}).status_code == 422
    assert client.post("/api/sites", json={"name": "x", "domain": "x.com", "is_demo": True}).json()["is_demo"] is False


def test_delete_site_cascades_to_sessions_and_events(client, session_factory):
    signup(client)
    site = create_site(client)
    site_id = uuid.UUID(site["id"])
    with session_factory() as db:
        db.add(VisitSession(site_id=site_id, session_key="s1", visitor_id="v1", pageviews=1))
        db.add(Event(event_id=uuid.uuid4(), site_id=site_id, session_key="s1", visitor_id="v1",
                     type="pageview", path="/"))
        db.commit()

    # last_event_at now reflects activity
    assert client.get(f"/api/sites/{site['id']}").json()["last_event_at"] is not None

    assert client.delete(f"/api/sites/{site['id']}").status_code == 204
    with session_factory() as db:
        assert db.query(Site).count() == 0
        assert db.query(VisitSession).count() == 0
        assert db.query(Event).count() == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("example.com", "example.com"),
        ("https://www.Example.com/path?q=1", "example.com"),
        ("http://blog.example.co.uk:8080", "blog.example.co.uk"),
        ("localhost", "localhost"),
        ("  SHOP.io ", "shop.io"),
    ],
)
def test_normalise_domain(raw, expected):
    assert normalise_domain(raw) == expected


@pytest.mark.parametrize("raw", ["", "not a domain", "http://", "exa mple.com", "-bad-.com"])
def test_normalise_domain_rejects(raw):
    with pytest.raises(ValueError):
        normalise_domain(raw)


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/health/db").json() == {"status": "ok", "database": "ok"}
    assert client.get("/").json()["status"] == "running"
