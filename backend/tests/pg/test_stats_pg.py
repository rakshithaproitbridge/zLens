"""Stats queries against real PostgreSQL (AT TIME ZONE, generate_series, FILTER, ON CONFLICT).

Each test builds a tiny, hand-made dataset where the right answer is obvious,
then checks the API returns exactly that.
"""
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Event, VisitSession
from tests.conftest import make_client, signup

D = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731  — shorthand for a UTC datetime
WEEK = "from=2026-12-01&to=2026-12-07&tz=UTC"


@pytest.fixture()
def site(pg_client):
    signup(pg_client)
    r = pg_client.post("/api/sites", json={"name": "Shop", "domain": "shop.example.com"})
    return uuid.UUID(r.json()["id"])


def add_session(factory, site_id, key, visitor, started, pageviews=1, **cols):
    with factory() as db:
        db.add(VisitSession(site_id=site_id, session_key=key, visitor_id=visitor,
                            started_at=started, last_seen_at=cols.pop("last_seen", started),
                            pageviews=pageviews, **cols))
        db.commit()


def add_event(factory, site_id, type_, ts, path="/", pv=None, visitor="v1", session="s1", **cols):
    with factory() as db:
        db.add(Event(event_id=uuid.uuid4(), site_id=site_id, session_key=session, visitor_id=visitor,
                     type=type_, ts=ts, path=path, pageview_id=pv, **cols))
        db.commit()


def get(client, site_id, endpoint, query=WEEK):
    r = client.get(f"/api/sites/{site_id}/stats/{endpoint}?{query}")
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- empty data

def test_empty_site_returns_zeros_not_errors(pg_client, site):
    s = get(pg_client, site, "summary")["current"]
    assert s == {
        "visitors": 0, "sessions": 0, "pageviews": 0,
        "bounce_rate": None,  # no sessions -> no bounce rate (never divide by zero)
        "avg_time_on_page_s": None, "avg_session_duration_s": None, "pages_per_session": None,
    }
    points = get(pg_client, site, "timeseries")["points"]
    assert [p["bucket"][:10] for p in points] == [f"2026-12-0{d}" for d in range(1, 8)]
    assert all(p["pageviews"] == p["sessions"] == p["visitors"] == 0 for p in points)
    assert get(pg_client, site, "breakdown", WEEK + "&dimension=source")["rows"] == []
    assert get(pg_client, site, "pages")["rows"] == []
    assert get(pg_client, site, "scroll")["pageviews_measured"] == 0
    assert get(pg_client, site, "events")["rows"] == []


def test_days_without_traffic_are_filled_with_zero(pg_client, pg_factory, site):
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 2, 10))
    add_session(pg_factory, site, "s2", "v2", D(2026, 12, 5, 10))
    points = get(pg_client, site, "timeseries")["points"]
    assert [p["sessions"] for p in points] == [0, 1, 0, 0, 1, 0, 0]


# --------------------------------------------------------------------------- date ranges

def test_range_boundaries_are_inclusive_of_whole_days(pg_client, pg_factory, site):
    add_session(pg_factory, site, "before", "v1", D(2026, 11, 30, 23, 59, 59))  # out
    add_session(pg_factory, site, "first", "v2", D(2026, 12, 1, 0, 0, 0))        # in
    add_session(pg_factory, site, "last", "v3", D(2026, 12, 7, 23, 59, 59))      # in
    add_session(pg_factory, site, "after", "v4", D(2026, 12, 8, 0, 0, 0))        # out
    assert get(pg_client, site, "summary")["current"]["sessions"] == 2


def test_previous_period_comparison(pg_client, pg_factory, site):
    add_session(pg_factory, site, "now1", "v1", D(2026, 12, 3, 12))
    add_session(pg_factory, site, "now2", "v2", D(2026, 12, 4, 12))
    add_session(pg_factory, site, "old1", "v3", D(2026, 11, 27, 12))  # previous week
    body = get(pg_client, site, "summary")
    assert body["current"]["sessions"] == 2
    assert body["previous"]["sessions"] == 1


# --------------------------------------------------------------------------- time zones

def test_timezone_moves_event_to_the_local_day(pg_client, pg_factory, site):
    # 20:00 UTC on 10 Dec is 01:30 on 11 Dec in India (UTC+5:30).
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 10, 20, 0))
    add_event(pg_factory, site, "pageview", D(2026, 12, 10, 20, 0))

    def sessions_on(day, tz):
        return get(pg_client, site, "summary", f"from={day}&to={day}&tz={tz}")["current"]["sessions"]

    assert sessions_on("2026-12-10", "UTC") == 1
    assert sessions_on("2026-12-10", "Asia/Kolkata") == 0
    assert sessions_on("2026-12-11", "Asia/Kolkata") == 1

    daily = get(pg_client, site, "timeseries", "from=2026-12-10&to=2026-12-11&tz=Asia/Kolkata")["points"]
    assert [(p["bucket"][:10], p["pageviews"]) for p in daily] == [("2026-12-10", 0), ("2026-12-11", 1)]


def test_sloppy_timezone_input_is_normalised_on_every_endpoint(pg_client, pg_factory, site):
    """Regression for the Swagger report: ' asia/kolkata ' must behave like 'Asia/Kolkata'."""
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 10, 20, 0))  # 11 Dec 01:30 IST
    add_event(pg_factory, site, "pageview", D(2026, 12, 10, 20, 0), pv=uuid.uuid4())
    for tz in ("Asia/Kolkata", " asia/kolkata ", '"Asia/Kolkata"', "UTC"):
        q = f"from=2026-12-11&to=2026-12-11&tz={tz}"
        for endpoint, extra in (("summary", ""), ("timeseries", ""), ("breakdown", "&dimension=source"),
                                ("pages", ""), ("scroll", ""), ("events", "")):
            r = pg_client.get(f"/api/sites/{site}/stats/{endpoint}?{q}{extra}")
            assert r.status_code == 200, (tz, endpoint, r.text)
        summary = get(pg_client, site, "summary", q)
        expected_tz = "UTC" if tz == "UTC" else "Asia/Kolkata"
        assert summary["range"]["tz"] == expected_tz
        assert summary["current"]["sessions"] == (0 if tz == "UTC" else 1)


def test_hourly_buckets_use_local_hours(pg_client, pg_factory, site):
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 10, 20, 0))  # 01:30 IST
    points = get(pg_client, site, "timeseries", "from=2026-12-11&to=2026-12-11&tz=Asia/Kolkata")["points"]
    assert len(points) == 24
    busy = [p["bucket"] for p in points if p["sessions"]]
    assert busy == ["2026-12-11T01:00:00"]


# --------------------------------------------------------------------------- visitors & sessions

def test_unique_visitors_vs_sessions(pg_client, pg_factory, site):
    # Visitor v1 came twice (2 sessions), v2 once: 2 visitors, 3 sessions.
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 2, 9))
    add_session(pg_factory, site, "s2", "v1", D(2026, 12, 5, 9))
    add_session(pg_factory, site, "s3", "v2", D(2026, 12, 5, 10))
    s = get(pg_client, site, "summary")["current"]
    assert (s["visitors"], s["sessions"]) == (2, 3)


def test_pageviews_and_pages_per_session(pg_client, pg_factory, site):
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 2, 9), pageviews=3)
    add_session(pg_factory, site, "s2", "v2", D(2026, 12, 2, 9), pageviews=1)
    for path in ("/", "/pricing", "/pricing", "/"):
        add_event(pg_factory, site, "pageview", D(2026, 12, 2, 9, 1), path=path, pv=uuid.uuid4())
    s = get(pg_client, site, "summary")["current"]
    assert s["pageviews"] == 4
    assert s["pages_per_session"] == 2.0


# --------------------------------------------------------------------------- bounce rate

def test_bounce_rate(pg_client, pg_factory, site):
    # Page views per session: 1, 1, 3, 2 -> 2 of 4 sessions bounced = 50%.
    for i, pv in enumerate([1, 1, 3, 2]):
        add_session(pg_factory, site, f"s{i}", f"v{i}", D(2026, 12, 3, 10), pageviews=pv)
    assert get(pg_client, site, "summary")["current"]["bounce_rate"] == 50.0


# --------------------------------------------------------------------------- traffic sources & dimensions

def test_traffic_source_breakdown(pg_client, pg_factory, site):
    sources = ["search"] * 3 + ["direct"] * 2 + ["social"]
    for i, src in enumerate(sources):
        add_session(pg_factory, site, f"s{i}", f"v{i}", D(2026, 12, 3, 10), source=src)
    rows = get(pg_client, site, "breakdown", WEEK + "&dimension=source")["rows"]
    assert [(r["value"], r["sessions"], r["pct"]) for r in rows] == [
        ("search", 3, 50.0),
        ("direct", 2, 33.3),
        ("social", 1, 16.7),
    ]


def test_country_unknown_and_device_breakdowns(pg_client, pg_factory, site):
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 3), country="IN", device="mobile")
    add_session(pg_factory, site, "s2", "v2", D(2026, 12, 3), country="IN", device="desktop")
    add_session(pg_factory, site, "s3", "v3", D(2026, 12, 3), country=None, device="mobile")
    countries = get(pg_client, site, "breakdown", WEEK + "&dimension=country")["rows"]
    assert [(r["value"], r["sessions"]) for r in countries] == [("IN", 2), (None, 1)]  # None = Unknown
    devices = get(pg_client, site, "breakdown", WEEK + "&dimension=device")["rows"]
    assert [(r["value"], r["sessions"]) for r in devices] == [("mobile", 2), ("desktop", 1)]


def test_referrer_breakdown_skips_direct(pg_client, pg_factory, site):
    add_session(pg_factory, site, "s1", "v1", D(2026, 12, 3), source="search", referrer_domain="google.com")
    add_session(pg_factory, site, "s2", "v2", D(2026, 12, 3), source="direct", referrer_domain=None)
    rows = get(pg_client, site, "breakdown", WEEK + "&dimension=referrer")["rows"]
    assert [r["value"] for r in rows] == ["google.com"]


# --------------------------------------------------------------------------- time on page & scroll

def test_time_on_page_uses_max_per_view_and_caps_outliers(pg_client, pg_factory, site):
    pv1, pv2 = uuid.uuid4(), uuid.uuid4()
    t = D(2026, 12, 3, 10)
    add_event(pg_factory, site, "pageview", t, path="/", pv=pv1)
    add_event(pg_factory, site, "pageview", t, path="/blog", pv=pv2)
    # pv1 reported twice (tab hidden, then closed): keep the larger, 8 s.
    add_event(pg_factory, site, "leave", t + timedelta(seconds=5), path="/", pv=pv1, duration_ms=5_000, scroll_depth=40)
    add_event(pg_factory, site, "leave", t + timedelta(seconds=9), path="/", pv=pv1, duration_ms=8_000, scroll_depth=60)
    # pv2: tab left open for an hour -> capped at 30 min.
    add_event(pg_factory, site, "leave", t + timedelta(hours=1), path="/blog", pv=pv2, duration_ms=3_600_000, scroll_depth=100)

    s = get(pg_client, site, "summary")["current"]
    assert s["avg_time_on_page_s"] == (8 + 1800) / 2  # 904.0

    pages = {r["path"]: r for r in get(pg_client, site, "pages")["rows"]}
    assert pages["/"]["avg_time_s"] == 8.0 and pages["/"]["avg_scroll_pct"] == 60
    assert pages["/blog"]["avg_time_s"] == 1800.0 and pages["/blog"]["avg_scroll_pct"] == 100

    scroll = get(pg_client, site, "scroll")
    assert scroll["pageviews_measured"] == 2
    assert [(lvl["depth"], lvl["pageviews"]) for lvl in scroll["reached"]] == [(25, 2), (50, 2), (75, 1), (100, 1)]


def test_top_pages_ordering(pg_client, pg_factory, site):
    for path, n in (("/a", 1), ("/b", 3), ("/c", 2)):
        for _ in range(n):
            add_event(pg_factory, site, "pageview", D(2026, 12, 3), path=path, pv=uuid.uuid4())
    rows = get(pg_client, site, "pages")["rows"]
    assert [(r["path"], r["pageviews"]) for r in rows] == [("/b", 3), ("/c", 2), ("/a", 1)]


def test_custom_events(pg_client, pg_factory, site):
    for name, visitor in (("signup", "v1"), ("signup", "v2"), ("signup", "v2"), ("cta_click", "v1")):
        add_event(pg_factory, site, "custom", D(2026, 12, 3), name=name, visitor=visitor)
    rows = get(pg_client, site, "events")["rows"]
    assert rows == [
        {"name": "signup", "count": 3, "visitors": 2},
        {"name": "cta_click", "count": 1, "visitors": 1},
    ]


# --------------------------------------------------------------------------- isolation & end-to-end

def test_tenant_isolation_on_postgres(pg_app, pg_factory):
    with make_client(pg_app) as alice, make_client(pg_app) as bob:
        signup(alice, "alice@example.com")
        signup(bob, "bob@example.com")
        site_id = alice.post("/api/sites", json={"name": "A", "domain": "a.com"}).json()["id"]
        add_session(pg_factory, uuid.UUID(site_id), "s1", "v1", D(2026, 12, 3))
        assert bob.get(f"/api/sites/{site_id}/stats/summary?{WEEK}").status_code == 404
        assert alice.get(f"/api/sites/{site_id}/stats/summary?{WEEK}").json()["current"]["sessions"] == 1


def test_funnel_on_postgres_orders_events_within_sessions(pg_client, pg_factory, site):
    t = D(2026, 12, 10, 20, 0)  # 11 Dec 01:30 in India
    flows = {
        "full": ["add_to_cart", "checkout_click"],
        "cart-only": ["add_to_cart", "add_to_cart"],
        "wrong-order": ["checkout_click", "add_to_cart"],
        "visit-only": [],
    }
    for key, names in flows.items():
        add_session(pg_factory, site, key, f"v-{key}", t)
        for i, name in enumerate(names, start=1):
            add_event(pg_factory, site, "custom", t + timedelta(seconds=i), session=key, visitor=f"v-{key}", name=name)
    f = get(pg_client, site, "funnel", "from=2026-12-11&to=2026-12-11&tz=Asia/Kolkata")
    assert [s["sessions"] for s in f["steps"]] == [4, 3, 1]
    assert f["overall_conversion_pct"] == 25.0
    # In UTC those sessions belong to 10 Dec, so 11 Dec (UTC) has nothing: the date filter applies.
    assert get(pg_client, site, "funnel", "from=2026-12-11&to=2026-12-11&tz=UTC")["total_sessions"] == 0


def test_demo_site_on_postgres_feeds_every_stats_endpoint(pg_client, site, monkeypatch):
    import random
    import time

    from app.services import demo as demo_module

    monkeypatch.setattr(demo_module, "_make_rng", lambda: random.Random(42))
    before = get(pg_client, site, "summary", "tz=UTC")  # the real site
    started = time.monotonic()
    demo = pg_client.post("/api/sites/demo")
    assert demo.status_code == 200, demo.text
    assert time.monotonic() - started < 30  # must be fast enough for a button click on Neon
    did = demo.json()["id"]
    q = "tz=Asia/Kolkata&range=30d"
    s = get(pg_client, did, "summary", "tz=Asia/Kolkata")["current"]
    assert s["sessions"] > 50 and s["pageviews"] > s["sessions"] and 20 < s["bounce_rate"] < 65
    assert s["avg_time_on_page_s"] and s["avg_time_on_page_s"] > 5
    assert get(pg_client, did, "breakdown", q + "&dimension=source")["rows"]
    assert get(pg_client, did, "events", q)["rows"]
    assert get(pg_client, did, "scroll", q)["pageviews_measured"] > 0
    assert get(pg_client, site, "summary", "tz=UTC") == before  # real site unaffected


def test_collect_then_stats_end_to_end(pg_client, site):
    """Events sent through /api/collect show up in today's stats (real ON CONFLICT path)."""
    tid = pg_client.get(f"/api/sites/{site}").json()["tracking_id"]
    pv = str(uuid.uuid4())
    page = {"event_id": str(uuid.uuid4()), "type": "pageview", "pageview_id": pv,
            "url": "https://shop.example.com/", "referrer": "https://www.google.com/"}
    body = json.dumps({"tracking_id": tid, "visitor_id": "v-1234567890", "session_id": "s-1234567890",
                       "events": [page]})
    headers = {"Content-Type": "text/plain", "X-Forwarded-For": "8.8.8.8",
               "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"}
    assert pg_client.post("/api/collect", content=body, headers=headers).status_code == 204
    assert pg_client.post("/api/collect", content=body, headers=headers).status_code == 204  # duplicate

    s = get(pg_client, site, "summary", "tz=UTC")["current"]  # default range ends today
    assert (s["pageviews"], s["sessions"], s["visitors"], s["bounce_rate"]) == (1, 1, 1, 100.0)
    sources = get(pg_client, site, "breakdown", "tz=UTC&dimension=source")["rows"]
    assert sources[0]["value"] == "search"
    countries = get(pg_client, site, "breakdown", "tz=UTC&dimension=country")["rows"]
    assert countries[0]["value"] == "US"
