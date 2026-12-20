"""Conversion funnel: ordering rules, maths, validation and website isolation.

The funnel query uses only portable SQL, so these run on SQLite; tests/pg covers Postgres.
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Event, VisitSession
from app.services.funnel import build_funnel, furthest_step_reached, parse_steps
from tests.conftest import make_client, signup

STEPS = ["add_to_cart", "checkout_click"]
D = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
WEEK = "from=2026-12-01&to=2026-12-07&tz=UTC"


# --------------------------------------------------------------------------- pure ordering logic

@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([], 0),                                                       # no events at all
        (["add_to_cart"], 1),                                          # stopped after step 1
        (["add_to_cart", "checkout_click"], 2),                        # completed in order
        (["add_to_cart", "add_to_cart", "checkout_click"], 2),         # repeats don't count twice
        (["checkout_click"], 0),                                       # skipped add_to_cart
        (["checkout_click", "add_to_cart"], 1),                        # wrong order: only step 1
        (["checkout_click", "add_to_cart", "checkout_click"], 2),      # wrong, then right order
        (["newsletter", "add_to_cart", "other", "checkout_click"], 2), # unrelated events ignored
    ],
)
def test_furthest_step_reached(events, expected):
    assert furthest_step_reached(events, STEPS) == expected


def test_build_funnel_maths():
    f = build_funnel(total_sessions=200, reached_counts=[50, 10], steps=STEPS)
    visit, cart, checkout = f["steps"]
    assert (visit["sessions"], visit["conversion_from_previous_pct"], visit["dropoff_sessions"]) == (200, None, 0)
    assert (cart["sessions"], cart["conversion_from_previous_pct"]) == (50, 25.0)
    assert (cart["dropoff_sessions"], cart["dropoff_pct"]) == (150, 75.0)
    assert (checkout["sessions"], checkout["conversion_from_previous_pct"]) == (10, 20.0)
    assert (checkout["dropoff_sessions"], checkout["dropoff_pct"]) == (40, 80.0)
    assert f["overall_conversion_pct"] == 5.0 and f["completed_sessions"] == 10


def test_build_funnel_no_sessions_never_divides_by_zero():
    f = build_funnel(0, [0, 0], STEPS)
    assert f["overall_conversion_pct"] is None
    assert all(s["sessions"] == 0 for s in f["steps"])
    assert f["steps"][1]["conversion_from_previous_pct"] is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, STEPS), ("", STEPS), (" add_to_cart , checkout_click ", STEPS), ("signup", ["signup"])],
)
def test_parse_steps(raw, expected):
    assert parse_steps(raw) == expected


@pytest.mark.parametrize("raw", ["a,b,c,d,e", "a,a", "bad<script>", "a,,b"])
def test_parse_steps_rejects(raw):
    with pytest.raises(ValueError):
        parse_steps(raw)


# --------------------------------------------------------------------------- API + database

@pytest.fixture()
def site(client):
    signup(client)
    return uuid.UUID(client.post("/api/sites", json={"name": "Shop", "domain": "shop.example"}).json()["id"])


def visit(factory, site_id, key, started, events=(), visitor="v1"):
    """A session that started at `started`, then custom events at +1 min, +2 min, ..."""
    with factory() as db:
        db.add(VisitSession(site_id=site_id, session_key=key, visitor_id=visitor, started_at=started,
                            last_seen_at=started, pageviews=1))
        for i, name in enumerate(events, start=1):
            db.add(Event(event_id=uuid.uuid4(), site_id=site_id, session_key=key, visitor_id=visitor,
                         type="custom", name=name, path="/menu", ts=started + timedelta(minutes=i)))
        db.commit()


def get_funnel(client, site_id, query=WEEK):
    r = client.get(f"/api/sites/{site_id}/stats/funnel?{query}")
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_site(client, site):
    f = get_funnel(client, site)
    assert [s["label"] for s in f["steps"]] == ["Visited the site", "add_to_cart", "checkout_click"]
    assert [s["sessions"] for s in f["steps"]] == [0, 0, 0]
    assert f["overall_conversion_pct"] is None


def test_counts_unique_sessions_in_order(client, session_factory, site):
    t = D(2026, 12, 3, 10)
    visit(session_factory, site, "s1", t, ["add_to_cart", "checkout_click"])               # full funnel
    visit(session_factory, site, "s2", t, ["add_to_cart", "add_to_cart", "add_to_cart"])  # repeats -> 1 cart
    visit(session_factory, site, "s3", t, ["checkout_click"])                             # skipped cart
    visit(session_factory, site, "s4", t, ["checkout_click", "add_to_cart"])              # wrong order
    visit(session_factory, site, "s5", t, [])                                             # just visited
    f = get_funnel(client, site)
    assert [s["sessions"] for s in f["steps"]] == [5, 3, 1]
    assert f["steps"][1]["conversion_from_previous_pct"] == 60.0
    assert (f["steps"][2]["dropoff_sessions"], f["steps"][2]["dropoff_pct"]) == (2, 66.7)
    assert f["overall_conversion_pct"] == 20.0


def test_steps_in_different_sessions_do_not_combine(client, session_factory, site):
    """Cart in one session + checkout in another (same visitor) is NOT a conversion."""
    t = D(2026, 12, 3, 10)
    visit(session_factory, site, "s1", t, ["add_to_cart"], visitor="same")
    visit(session_factory, site, "s2", t + timedelta(hours=2), ["checkout_click"], visitor="same")
    assert [s["sessions"] for s in get_funnel(client, site)["steps"]] == [2, 1, 0]


def test_date_range_applies_to_session_start(client, session_factory, site):
    visit(session_factory, site, "in", D(2026, 12, 7, 23, 50), ["add_to_cart", "checkout_click"])  # events spill past midnight
    visit(session_factory, site, "out", D(2026, 12, 8, 1), ["add_to_cart", "checkout_click"])
    visit(session_factory, site, "before", D(2026, 11, 30, 23), ["add_to_cart"])
    assert [s["sessions"] for s in get_funnel(client, site)["steps"]] == [1, 1, 1]


def test_events_before_session_start_are_ignored(client, session_factory, site):
    t = D(2026, 12, 3, 10)
    visit(session_factory, site, "s1", t, [])
    with session_factory() as db:  # e.g. a stale queued event carrying this session key
        db.add(Event(event_id=uuid.uuid4(), site_id=site, session_key="s1", visitor_id="v1", type="custom",
                     name="add_to_cart", path="/", ts=t - timedelta(minutes=5)))
        db.commit()
    assert [s["sessions"] for s in get_funnel(client, site)["steps"]] == [1, 0, 0]


def test_custom_steps(client, session_factory, site):
    visit(session_factory, site, "s1", D(2026, 12, 3, 10), ["newsletter_signup"])
    f = get_funnel(client, site, WEEK + "&steps=newsletter_signup")
    assert [(s["label"], s["sessions"]) for s in f["steps"]] == [("Visited the site", 1), ("newsletter_signup", 1)]


@pytest.mark.parametrize("steps", ["a,b,c,d,e", "a,a", "bad%3Cscript%3E"])
def test_invalid_steps_rejected(client, site, steps):
    assert client.get(f"/api/sites/{site}/stats/funnel?{WEEK}&steps={steps}").status_code == 422


def test_website_isolation(app, session_factory):
    with make_client(app) as alice, make_client(app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        a_site = uuid.UUID(alice.post("/api/sites", json={"name": "A", "domain": "a.example"}).json()["id"])
        b_site = uuid.UUID(bob.post("/api/sites", json={"name": "B", "domain": "b.example"}).json()["id"])
        visit(session_factory, a_site, "shared-key", D(2026, 12, 3, 10), ["add_to_cart", "checkout_click"])
        # Bob's site has a session with the SAME session key: must not pick up Alice's events.
        visit(session_factory, b_site, "shared-key", D(2026, 12, 3, 10), [])

        assert bob.get(f"/api/sites/{a_site}/stats/funnel?{WEEK}").status_code == 404
        assert [s["sessions"] for s in get_funnel(bob, b_site)["steps"]] == [1, 0, 0]
        assert [s["sessions"] for s in get_funnel(alice, a_site)["steps"]] == [1, 1, 1]


def test_requires_login(client, site):
    client.post("/api/auth/logout")
    assert client.get(f"/api/sites/{site}/stats/funnel").status_code == 401
