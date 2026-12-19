import json
import uuid

import pytest

from app.models import Event, Site, User, VisitSession
from app.services.ingest import collect_rate_limiter, site_cache

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
TID = "zl_TestSite0001"
DEMO_TID = "zl_DemoSite0001"


@pytest.fixture(autouse=True)
def _reset_caches():
    site_cache.clear()
    collect_rate_limiter.clear()
    yield
    site_cache.clear()
    collect_rate_limiter.clear()


@pytest.fixture()
def site(session_factory):
    with session_factory() as db:
        owner = User(email="o@example.com", password_hash="x")
        db.add(owner)
        db.flush()
        s = Site(owner_id=owner.id, name="Shop", domain="shop.example.com", tracking_id=TID)
        demo = Site(owner_id=owner.id, name="Demo", domain="demo.zlens", tracking_id=DEMO_TID, is_demo=True)
        db.add_all([s, demo])
        db.commit()
        return s


def pageview(url="https://shop.example.com/", referrer=None, pv_id=None, **extra):
    return {
        "event_id": str(uuid.uuid4()),
        "type": "pageview",
        "pageview_id": str(pv_id or uuid.uuid4()),
        "url": url,
        "title": "Shop",
        "referrer": referrer,
        "screen_width": 1920,
        **extra,
    }


def leave(pv_id, duration_ms=5000, scroll_depth=50, url="https://shop.example.com/"):
    return {
        "event_id": str(uuid.uuid4()),
        "type": "leave",
        "pageview_id": str(pv_id),
        "url": url,
        "duration_ms": duration_ms,
        "scroll_depth": scroll_depth,
    }


def post(client, events, tid=TID, visitor="v-0000000001", session="s-0000000001",
         ua=CHROME, ip="8.8.8.8", raw=None):
    body = raw if raw is not None else json.dumps(
        {"tracking_id": tid, "visitor_id": visitor, "session_id": session, "events": events}
    )
    return client.post(
        "/api/collect",
        content=body,
        headers={"Content-Type": "text/plain", "User-Agent": ua, "X-Forwarded-For": f"{ip}, 10.0.0.1"},
    )


def sessions(session_factory):
    with session_factory() as db:
        return db.query(VisitSession).order_by(VisitSession.id).all()


def events(session_factory):
    with session_factory() as db:
        return db.query(Event).order_by(Event.id).all()


def test_first_pageview_creates_enriched_session(client, site, session_factory):
    r = post(client, [pageview("https://shop.example.com/pricing?utm_source=google&utm_medium=cpc",
                               referrer="https://www.google.com/")])
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == "*"

    [s] = sessions(session_factory)
    assert s.pageviews == 1
    assert s.entry_path == "/pricing"
    assert s.source == "search"
    assert s.utm_source == "google"
    assert s.country == "US"
    assert (s.device, s.browser, s.os) == ("desktop", "Chrome", "Windows")
    assert s.is_suspect_domain is False

    [e] = events(session_factory)
    assert e.type == "pageview" and e.path == "/pricing"


def test_second_pageview_same_session_increments(client, site, session_factory):
    post(client, [pageview("https://shop.example.com/")])
    post(client, [pageview("https://shop.example.com/about", referrer="https://shop.example.com/")])
    [s] = sessions(session_factory)
    assert s.pageviews == 2
    assert s.entry_path == "/" and s.exit_path == "/about"
    assert s.source == "direct"  # source fixed by the first page view


def test_duplicate_event_is_ignored(client, site, session_factory):
    ev = pageview()
    assert post(client, [ev]).status_code == 204
    assert post(client, [ev]).status_code == 204  # retry of the exact same event
    assert len(events(session_factory)) == 1
    assert sessions(session_factory)[0].pageviews == 1  # bounce stays correct


def test_leave_event_stored_and_session_touched(client, site, session_factory):
    pv = uuid.uuid4()
    post(client, [pageview(pv_id=pv), leave(pv, duration_ms=12_000, scroll_depth=80)])
    evs = events(session_factory)
    assert [e.type for e in evs] == ["pageview", "leave"]
    assert evs[1].duration_ms == 12_000 and evs[1].scroll_depth == 80
    assert evs[1].ts > evs[0].ts  # order within a batch preserved
    assert sessions(session_factory)[0].pageviews == 1


def test_custom_event(client, site, session_factory):
    post(client, [pageview(), {"event_id": str(uuid.uuid4()), "type": "custom", "name": "signup",
                              "props": {"plan": "pro"}, "url": "https://shop.example.com/"}])
    custom = [e for e in events(session_factory) if e.type == "custom"][0]
    assert custom.name == "signup" and custom.props == {"plan": "pro"}


def test_new_session_and_returning_visitor(client, site, session_factory):
    post(client, [pageview()], session="s-0000000001")
    post(client, [pageview()], session="s-0000000002")  # same visitor, days later
    ss = sessions(session_factory)
    assert len(ss) == 2
    assert {s.visitor_id for s in ss} == {"v-0000000001"}


def test_mobile_and_unknown_country(client, site, session_factory):
    post(client, [pageview()], ua=IPHONE, ip="192.168.0.5")
    [s] = sessions(session_factory)
    assert (s.device, s.os) == ("mobile", "iOS")
    assert s.country is None  # shown as "Unknown"


def test_foreign_domain_is_flagged_not_blocked(client, site, session_factory):
    assert post(client, [pageview("https://copycat.com/")]).status_code == 204
    assert sessions(session_factory)[0].is_suspect_domain is True


def test_bots_are_silently_dropped(client, site, session_factory):
    r = post(client, [pageview()], ua="Mozilla/5.0 (compatible; Googlebot/2.1)")
    assert r.status_code == 204
    assert events(session_factory) == []


def test_unknown_tracking_id(client, site, session_factory):
    assert post(client, [pageview()], tid="zl_DoesNotExist").status_code == 404
    assert events(session_factory) == []


def test_demo_site_rejects_live_events(client, site, session_factory):
    assert post(client, [pageview()], tid=DEMO_TID).status_code == 403
    assert events(session_factory) == []


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "{}",
        json.dumps({"tracking_id": "bad", "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                    "events": [pageview()]}),
        json.dumps({"tracking_id": TID, "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                    "events": []}),
        json.dumps({"tracking_id": TID, "visitor_id": "<script>", "session_id": "s-0000000001",
                    "events": [pageview()]}),
        # custom event without a name
        json.dumps({"tracking_id": TID, "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                    "events": [{"event_id": str(uuid.uuid4()), "type": "custom", "url": "https://a.com"}]}),
        # unknown event type
        json.dumps({"tracking_id": TID, "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                    "events": [{**pageview(), "type": "hack"}]}),
        # scroll depth out of range
        json.dumps({"tracking_id": TID, "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                    "events": [leave(uuid.uuid4(), scroll_depth=150)]}),
    ],
)
def test_invalid_payloads_rejected(client, site, session_factory, raw):
    assert post(client, None, raw=raw).status_code == 400
    assert events(session_factory) == []


def test_too_many_events_in_batch(client, site):
    assert post(client, [pageview() for _ in range(21)]).status_code == 400


def test_oversized_body_rejected(client, site):
    assert post(client, None, raw="x" * (17 * 1024)).status_code == 413


def test_long_title_truncated_not_rejected(client, site, session_factory):
    assert post(client, [pageview(title="T" * 5000)]).status_code == 204
    assert len(events(session_factory)[0].title) == 512


def test_rate_limit(client, site):
    collect_rate_limiter.limit = 3
    try:
        codes = [post(client, [pageview()], ip="5.5.5.5").status_code for _ in range(5)]
    finally:
        collect_rate_limiter.limit = 120
    assert codes == [204, 204, 204, 429, 429]
    assert post(client, [pageview()], ip="6.6.6.6").status_code == 204  # other visitors unaffected


def test_preflight_and_sdk_served(client):
    r = client.options("/api/collect")
    assert r.status_code == 204 and r.headers["access-control-allow-origin"] == "*"
    js = client.get("/zlens.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert js.headers["access-control-allow-origin"] == "*"
    assert "data-site-id" in js.text


def test_ip_is_never_stored(client, site, session_factory):
    post(client, [pageview()], ip="8.8.4.4")
    with session_factory() as db:
        for model in (Event, VisitSession):
            for row in db.query(model).all():
                assert "8.8.4.4" not in json.dumps({c.name: str(getattr(row, c.name)) for c in model.__table__.columns})


def test_cloudflare_ip_header_preferred_over_spoofable_forwarded_for(client, site, session_factory):
    body = json.dumps({"tracking_id": TID, "visitor_id": "v-0000000001", "session_id": "s-0000000001",
                       "events": [pageview()]})
    client.post("/api/collect", content=body, headers={
        "Content-Type": "text/plain", "User-Agent": CHROME,
        "X-Forwarded-For": "8.8.8.8",          # forged by the visitor (US)
        "CF-Connecting-IP": "49.204.0.1",      # set by Cloudflare (India)
    })
    assert sessions(session_factory)[0].country == "IN"


def test_deleted_site_stops_accepting_after_cache_expiry(client, site, session_factory):
    assert post(client, [pageview()]).status_code == 204
    with session_factory() as db:
        db.delete(db.get(Site, site.id))
        db.commit()
    site_cache.clear()  # simulates the 60 s cache expiring
    assert post(client, [pageview()]).status_code == 404
