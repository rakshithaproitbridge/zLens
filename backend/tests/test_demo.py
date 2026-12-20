"""Demo (simulated data) site: created per user, clearly flagged, and NEVER touches real sites."""
import json
import random
import uuid
from collections import Counter
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.models import Event, Site, VisitSession
from app.services import demo as demo_module
from app.services.demo import DEMO_NAME, _clear_demo_data
from tests.conftest import make_client, signup


@pytest.fixture(autouse=True)
def _seeded(monkeypatch):
    """Reproducible 'random' demo data in tests (the live feature stays random)."""
    seeds = iter(range(1000, 2000))
    monkeypatch.setattr(demo_module, "_make_rng", lambda: random.Random(next(seeds)))


def snapshot(factory, site_id):
    """Everything stored for one site, to prove it is unchanged."""
    with factory() as db:
        sessions = sorted((s.session_key, s.pageviews, s.source) for s in
                          db.scalars(select(VisitSession).where(VisitSession.site_id == site_id)))
        events = sorted(str(e.event_id) for e in db.scalars(select(Event).where(Event.site_id == site_id)))
        site = db.get(Site, site_id)
        return sessions, events, (site.name, site.domain, site.tracking_id, site.is_demo)


@pytest.fixture()
def real_site(client, session_factory):
    """A real (non-demo) site with some real tracked data, like Brewline in production."""
    signup(client)
    site = client.post("/api/sites", json={"name": "Brewline", "domain": "brewline.example"}).json()
    sid = uuid.UUID(site["id"])
    with session_factory() as db:
        db.add(VisitSession(site_id=sid, session_key="real-s1", visitor_id="real-v1", pageviews=2, source="social"))
        for _ in range(3):
            db.add(Event(event_id=uuid.uuid4(), site_id=sid, session_key="real-s1", visitor_id="real-v1",
                         type="pageview", path="/"))
        db.commit()
    return site


def test_demo_site_is_created_flagged_and_filled(client, real_site, session_factory):
    r = client.post("/api/sites/demo")
    assert r.status_code == 200, r.text
    demo = r.json()
    assert demo["is_demo"] is True
    assert demo["name"] == DEMO_NAME
    assert demo["id"] != real_site["id"] and demo["tracking_id"] != real_site["tracking_id"]
    assert demo["last_event_at"] is not None

    with session_factory() as db:
        did = uuid.UUID(demo["id"])
        sessions = db.scalars(select(VisitSession).where(VisitSession.site_id == did)).all()
        events = db.scalars(select(Event).where(Event.site_id == did)).all()
    assert 600 < len(sessions) < 4000
    types = Counter(e.type for e in events)
    assert types["pageview"] > len(sessions) and types["leave"] > 0 and types["custom"] > 0

    # Internal consistency: each session's counter equals its stored page views.
    pv_per_session = Counter(e.session_key for e in events if e.type == "pageview")
    assert all(s.pageviews == pv_per_session[s.session_key] for s in sessions)
    bounce = sum(s.pageviews == 1 for s in sessions) / len(sessions)
    assert 0.25 < bounce < 0.6
    # Nothing in the future; spans ~30 days.
    now = datetime.now(UTC)
    stamps = [e.ts.replace(tzinfo=UTC) if e.ts.tzinfo is None else e.ts for e in events]
    assert max(stamps) <= now
    assert (now - min(stamps)).days >= 28


def test_real_site_untouched_by_create_and_regenerate(client, real_site, session_factory):
    rid = uuid.UUID(real_site["id"])
    before = snapshot(session_factory, rid)

    first = client.post("/api/sites/demo").json()
    second = client.post("/api/sites/demo").json()  # regenerate

    assert snapshot(session_factory, rid) == before  # real data identical, row for row
    assert first["id"] == second["id"]  # same demo site, data replaced
    assert first["tracking_id"] == second["tracking_id"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Site).where(Site.is_demo.is_(True))) == 1


def test_regenerate_replaces_only_demo_data(client, session_factory):
    signup(client)
    demo_id = uuid.UUID(client.post("/api/sites/demo").json()["id"])
    old_keys = {s for s, *_ in snapshot(session_factory, demo_id)[0]}
    client.post("/api/sites/demo")
    new_keys = {s for s, *_ in snapshot(session_factory, demo_id)[0]}
    assert old_keys.isdisjoint(new_keys)  # fresh data, no leftovers or duplicates


def test_demo_sites_are_per_user(app, session_factory):
    with make_client(app) as alice, make_client(app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        a_demo = alice.post("/api/sites/demo").json()
        a_before = snapshot(session_factory, uuid.UUID(a_demo["id"]))
        b_demo = bob.post("/api/sites/demo").json()
        assert a_demo["id"] != b_demo["id"]
        assert snapshot(session_factory, uuid.UUID(a_demo["id"])) == a_before  # Bob didn't touch Alice's
        assert bob.get(f"/api/sites/{a_demo['id']}").status_code == 404
        assert [s["name"] for s in bob.get("/api/sites").json()] == [DEMO_NAME]


def test_clear_refuses_real_sites(client, real_site, session_factory):
    with session_factory() as db:
        site = db.get(Site, uuid.UUID(real_site["id"]))
        with pytest.raises(ValueError):
            _clear_demo_data(db, site)


def test_demo_site_refuses_live_tracking(client):
    signup(client)
    demo = client.post("/api/sites/demo").json()
    body = json.dumps({"tracking_id": demo["tracking_id"], "visitor_id": "v-0000000001",
                       "session_id": "s-0000000001",
                       "events": [{"event_id": str(uuid.uuid4()), "type": "pageview",
                                   "pageview_id": str(uuid.uuid4()), "url": "https://x.example/"}]})
    r = client.post("/api/collect", content=body, headers={
        "Content-Type": "text/plain", "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0 Safari/537.36"})
    assert r.status_code == 403


def test_demo_requires_login_and_is_rate_limited(client):
    assert client.post("/api/sites/demo").status_code == 401
    signup(client)
    codes = [client.post("/api/sites/demo").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
