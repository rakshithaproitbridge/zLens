"""Stats tests that don't need PostgreSQL: date-window maths, validation, tenant isolation."""
from datetime import UTC, date, datetime

import pytest

from app.services.stats import Window
from tests.conftest import make_client, signup


# --------------------------------------------------------------------------- Window maths

def test_window_utc():
    w = Window.build(date(2026, 12, 1), date(2026, 12, 7), "UTC")
    assert w.start_utc == datetime(2026, 12, 1, tzinfo=UTC)
    assert w.end_utc == datetime(2026, 12, 8, tzinfo=UTC)  # exclusive end = day after 'to'
    assert w.days == 7 and w.interval == "day"


def test_window_india_is_shifted_by_5h30():
    w = Window.build(date(2026, 12, 10), date(2026, 12, 10), "Asia/Kolkata")
    # Midnight in India is 18:30 the previous evening in UTC.
    assert w.start_utc.astimezone(UTC) == datetime(2026, 12, 9, 18, 30, tzinfo=UTC)
    assert w.end_utc.astimezone(UTC) == datetime(2026, 12, 10, 18, 30, tzinfo=UTC)
    assert w.interval == "hour"  # single day -> hourly chart


def test_window_dst_day_is_23_hours():
    # US clocks jump forward on 8 March 2026: that local day only has 23 hours.
    w = Window.build(date(2026, 3, 8), date(2026, 3, 8), "America/New_York")
    assert (w.end_utc - w.start_utc).total_seconds() == 23 * 3600


def test_previous_period_same_length_immediately_before():
    w = Window.build(date(2026, 12, 8), date(2026, 12, 14), "UTC")
    p = w.previous()
    assert (p.from_date, p.to_date) == (date(2026, 12, 1), date(2026, 12, 7))
    assert p.days == w.days


# --------------------------------------------------------------------------- validation & isolation

@pytest.fixture()
def owner_and_site(client):
    signup(client)
    site = client.post("/api/sites", json={"name": "Shop", "domain": "shop.com"}).json()
    return client, site["id"]


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("from=2026-12-10&to=2026-12-01", 422),          # reversed range
        ("from=2025-01-01&to=2026-12-31", 422),          # longer than 366 days
        ("tz=Mars/Olympus_Mons", 422),                   # unknown timezone
        ("tz=../../etc/passwd", 422),                    # path-like garbage
        ("from=not-a-date", 422),
        ("from=2026-12-01&to=2026-12-31&interval=hour", 422),  # hourly limited to 7 days
    ],
)
def test_invalid_ranges_rejected(owner_and_site, query, status):
    client, site_id = owner_and_site
    assert client.get(f"/api/sites/{site_id}/stats/summary?{query}").status_code == status


def test_invalid_dimension_rejected(owner_and_site):
    client, site_id = owner_and_site
    r = client.get(f"/api/sites/{site_id}/stats/breakdown?dimension=password_hash")
    assert r.status_code == 422  # only whitelisted columns can be grouped by


def test_stats_require_login(client):
    signup(client)
    site_id = client.post("/api/sites", json={"name": "S", "domain": "s.com"}).json()["id"]
    client.post("/api/auth/logout")
    assert client.get(f"/api/sites/{site_id}/stats/summary").status_code == 401


@pytest.mark.parametrize(
    "path", ["summary", "timeseries", "breakdown?dimension=source", "pages", "scroll", "events"]
)
def test_other_users_stats_are_404(app, path):
    with make_client(app) as alice, make_client(app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        site_id = alice.post("/api/sites", json={"name": "A", "domain": "a.com"}).json()["id"]
        sep = "&" if "?" in path else "?"
        r = bob.get(f"/api/sites/{site_id}/stats/{path}{sep}from=2026-12-01&to=2026-12-07")
        assert r.status_code == 404
