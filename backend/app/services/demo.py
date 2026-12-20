"""Generate the clearly-labelled "Demo (simulated data)" website.

Safety rules (enforced in code and covered by tests):
  * Only a site with is_demo=True is ever written to or cleared here.
  * Clearing deletes rows WHERE site_id = <that demo site> only; real sites are never touched.
  * Live tracking events are refused for demo sites (see routers/collect.py), so real and
    simulated data can never mix.

The traffic is random but realistic: weekday/weekend and time-of-day patterns, ~40% bounce,
returning visitors, a mix of sources, devices and countries, custom events and scroll depth.
"""
from __future__ import annotations

import math
import random
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.models import Event, Site, User, VisitSession
from app.services.sites import generate_tracking_id

DEMO_NAME = "Demo (simulated data)"
DEMO_DOMAIN = "demo-coffee.example"
DAYS = 30
IST = timedelta(hours=5, minutes=30)  # the simulated audience is mostly in India


def _weighted(rng: random.Random, options: dict) -> object:
    return rng.choices(list(options), weights=list(options.values()))[0]


# Tests replace this with a seeded generator so their data is reproducible.
_make_rng = random.Random

_EVENT_DEFAULTS = dict(pageview_id=None, title=None, name=None, props=None,
                       duration_ms=None, scroll_depth=None, client_ts=None)
ROWS_PER_INSERT = 1000  # one multi-row INSERT per 1000 rows (well under Postgres' 65k-parameter limit)


SOURCES = {
    "search": {"google.com": 80, "bing.com": 12, "duckduckgo.com": 8},
    "social": {"instagram.com": 40, "linkedin.com": 25, "t.co": 15, "facebook.com": 20},
    "referral": {"coffeegeek.example": 40, "brewguide.example": 35, "news.ycombinator.com": 0, "medium.com": 25},
    "direct": {None: 1},
}
SOURCE_WEIGHTS = {"search": 40, "direct": 26, "social": 18, "referral": 16}
CAMPAIGNS = {"winter_sale": 60, "newsletter_dec": 40}
DEVICES = {"mobile": 55, "desktop": 38, "tablet": 7}
BROWSERS = {
    "mobile": {"Chrome": 60, "Safari": 30, "Samsung Internet": 10},
    "desktop": {"Chrome": 62, "Edge": 15, "Firefox": 10, "Safari": 13},
    "tablet": {"Safari": 60, "Chrome": 40},
}
OSES = {
    "mobile": {"Android": 68, "iOS": 32},
    "desktop": {"Windows": 64, "macOS": 28, "Linux": 8},
    "tablet": {"iPadOS": 60, "Android": 40},
}
COUNTRIES = {"IN": 46, "US": 14, "GB": 7, "DE": 5, "CA": 4, "AU": 4, "SG": 4, "AE": 4, "FR": 3, "NL": 3, None: 3, "JP": 3}
ENTRY_PAGES = {"/": 45, "/blog/pour-over-guide": 22, "/menu": 18, "/about": 8, "/contact": 4, "/blog": 3}
NEXT_PAGES = {"/menu": 35, "/": 15, "/blog": 12, "/blog/pour-over-guide": 12, "/about": 12, "/contact": 14}
TITLES = {
    "/": "Brewline Coffee — Small-batch coffee roasters",
    "/menu": "Menu — Brewline Coffee",
    "/blog": "Journal — Brewline Coffee",
    "/blog/pour-over-guide": "How to brew better pour-over at home",
    "/about": "About — Brewline Coffee",
    "/contact": "Contact — Brewline Coffee",
}
PAGES_PER_SESSION = {1: 41, 2: 25, 3: 15, 4: 10, 5: 6, 6: 3}
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 9, 9, 9, 8, 8, 7, 7, 7, 8, 9, 9, 7, 4, 2]  # IST local hours


def _sessions_for_day(rng: random.Random, day_index: int, weekday: int) -> int:
    """~35-95 sessions a day: gentle growth over the month, quieter weekends, some noise."""
    trend = 45 + day_index * 1.2
    weekend = 0.7 if weekday >= 5 else 1.0
    return max(5, int(rng.gauss(trend * weekend, trend * 0.12)))


def _time_on_page_ms(rng: random.Random, path: str) -> int:
    median = 95_000 if path.startswith("/blog/") else 35_000
    return int(min(rng.lognormvariate(math.log(median), 0.8), 25 * 60_000))


def _scroll_depth(rng: random.Random, path: str) -> int:
    if path in ("/contact", "/about"):
        return rng.choice([100, 100, 90, 75])
    if path.startswith("/blog/"):
        return int(min(100, max(10, rng.betavariate(2.2, 1.4) * 100)))
    return int(min(100, max(20, rng.betavariate(2.8, 1.6) * 100)))


def _clear_demo_data(db: Session, site: Site) -> None:
    if not site.is_demo:  # hard guard: never clear a real website
        raise ValueError("Refusing to clear data of a non-demo site")
    db.execute(delete(Event).where(Event.site_id == site.id))
    db.execute(delete(VisitSession).where(VisitSession.site_id == site.id))


def create_or_refresh_demo_site(db: Session, user: User, now: datetime | None = None) -> Site:
    now = now or datetime.now(UTC)
    site = db.scalar(select(Site).where(Site.owner_id == user.id, Site.is_demo.is_(True)))
    if site is None:
        site = Site(
            owner_id=user.id,
            name=DEMO_NAME,
            domain=DEMO_DOMAIN,
            tracking_id=generate_tracking_id(db),
            is_demo=True,
        )
        db.add(site)
        db.flush()
    else:
        _clear_demo_data(db, site)

    rng = _make_rng()
    sessions: list[dict] = []
    events: list[dict] = []
    returning_pool: list[str] = []
    start_day = (now + IST).date() - timedelta(days=DAYS - 1)

    for day_index in range(DAYS):
        local_day = start_day + timedelta(days=day_index)
        for _ in range(_sessions_for_day(rng, day_index, local_day.weekday())):
            hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
            local_start = datetime(local_day.year, local_day.month, local_day.day, hour,
                                   rng.randrange(60), rng.randrange(60))
            t = local_start.replace(tzinfo=UTC) - IST  # local IST wall-clock -> UTC instant
            if t > now:
                continue  # no future traffic on the current day

            if returning_pool and rng.random() < 0.28:
                visitor = rng.choice(returning_pool)
            else:
                visitor = str(uuid.UUID(int=rng.getrandbits(128), version=4))
                returning_pool.append(visitor)
            session_key = str(uuid.UUID(int=rng.getrandbits(128), version=4))

            source = _weighted(rng, SOURCE_WEIGHTS)
            referrer = _weighted(rng, {k: v for k, v in SOURCES[source].items() if v})
            campaign = _weighted(rng, CAMPAIGNS) if source in ("social", "referral") and rng.random() < 0.3 else None
            device = _weighted(rng, DEVICES)
            n_pages = _weighted(rng, PAGES_PER_SESSION)

            path = _weighted(rng, ENTRY_PAGES)
            entry_path = path
            pageviews = 0
            last_seen = t
            for page_no in range(n_pages):
                if t > now:
                    break
                if page_no:
                    path = _weighted(rng, {p: w for p, w in NEXT_PAGES.items() if p != path})
                pageviews += 1
                pv = uuid.uuid4()
                duration = _time_on_page_ms(rng, path)
                events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                   visitor_id=visitor, type="pageview", pageview_id=pv, path=path,
                                   title=TITLES[path], ts=t))
                if path == "/menu" and rng.random() < 0.35:
                    events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                       visitor_id=visitor, type="custom", name="add_to_cart", path=path,
                                       ts=t + timedelta(seconds=rng.randint(5, 40))))
                    if rng.random() < 0.35:
                        events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                           visitor_id=visitor, type="custom", name="checkout_click", path=path,
                                           ts=t + timedelta(seconds=rng.randint(41, 80))))
                if path == "/contact" and rng.random() < 0.3:
                    events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                       visitor_id=visitor, type="custom", name="contact_submit", path=path,
                                       ts=t + timedelta(seconds=rng.randint(30, 120))))
                if path == "/" and rng.random() < 0.06:
                    events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                       visitor_id=visitor, type="custom", name="newsletter_signup", path=path,
                                       ts=t + timedelta(seconds=rng.randint(10, 60))))
                leave_at = t + timedelta(milliseconds=duration)
                if leave_at <= now:
                    events.append(dict(event_id=uuid.uuid4(), site_id=site.id, session_key=session_key,
                                       visitor_id=visitor, type="leave", pageview_id=pv, path=path,
                                       duration_ms=duration, scroll_depth=_scroll_depth(rng, path), ts=leave_at))
                last_seen = min(leave_at, now)
                t = leave_at + timedelta(seconds=rng.randint(1, 8))

            sessions.append(dict(
                site_id=site.id, session_key=session_key, visitor_id=visitor,
                started_at=local_start.replace(tzinfo=UTC) - IST, last_seen_at=last_seen,
                pageviews=pageviews, entry_path=entry_path, exit_path=path,
                source=source, referrer_domain=referrer,
                utm_source=(referrer or "newsletter").split(".")[0] if campaign else None,
                utm_medium=source if campaign else None, utm_campaign=campaign,
                country=_weighted(rng, COUNTRIES), device=device,
                browser=_weighted(rng, BROWSERS[device]), os=_weighted(rng, OSES[device]),
                is_suspect_domain=False,
            ))

    # Bulk insert as multi-row "INSERT ... VALUES (...), (...), ..." statements: a handful of
    # round trips to the database instead of one per row (which took minutes on a remote DB).
    # Every row needs the same columns for a multi-row VALUES list, hence the defaults.
    event_rows = [{**_EVENT_DEFAULTS, **e} for e in events]
    for table, rows in ((VisitSession, sessions), (Event, event_rows)):
        for i in range(0, len(rows), ROWS_PER_INSERT):
            db.execute(insert(table).values(rows[i:i + ROWS_PER_INSERT]))
    db.commit()
    db.refresh(site)
    return site
