"""Store validated SDK events.

Key guarantees:
  * Idempotent: each event has a client-generated UUID with a UNIQUE constraint.
    A retried/duplicated delivery is ignored, and session counters are only updated
    when the event was genuinely new, so duplicates can't inflate page views or bounce.
  * Server time is the source of truth for `ts` (client clocks can be wrong).
  * The visitor's IP is used for the country lookup and then discarded.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.models import Event, Site, VisitSession
from app.schemas.collect import CollectPayload
from app.services.enrichment import (
    classify_source,
    country_from_ip,
    is_same_site,
    parse_page_url,
    parse_user_agent,
)

# --------------------------------------------------------------------------- site lookup cache


@dataclass(frozen=True)
class SiteRef:
    id: uuid.UUID
    domain: str
    is_demo: bool


class SiteCache:
    """tracking_id -> site, cached for a minute so each event doesn't need an extra query.
    Unknown ids are cached too, so spam with fake ids can't hammer the database."""

    def __init__(self, ttl_seconds: float = 60.0) -> None:
        self.ttl = ttl_seconds
        self._data: dict[str, tuple[float, SiteRef | None]] = {}
        self._lock = threading.Lock()

    def get(self, db: Session, tracking_id: str) -> SiteRef | None:
        now = time.monotonic()
        with self._lock:
            hit = self._data.get(tracking_id)
            if hit and now - hit[0] < self.ttl:
                return hit[1]
        row = db.execute(
            select(Site.id, Site.domain, Site.is_demo).where(Site.tracking_id == tracking_id)
        ).first()
        ref = SiteRef(row.id, row.domain, row.is_demo) if row else None
        with self._lock:
            if len(self._data) > 10_000:
                self._data.clear()
            self._data[tracking_id] = (now, ref)
        return ref

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


site_cache = SiteCache()

# --------------------------------------------------------------------------- rate limiting


class RateLimiter:
    """Fixed-window counter per key (client IP). In-memory is fine for one server instance;
    with several instances this would move to Redis."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            start, count = self._hits.get(key, (now, 0))
            if now - start >= self.window:
                start, count = now, 0
            if count >= self.limit:
                return False
            if len(self._hits) > 50_000:
                self._hits.clear()
            self._hits[key] = (start, count + 1)
            return True

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


collect_rate_limiter = RateLimiter(limit=120, window_seconds=60)

# --------------------------------------------------------------------------- ingestion


def _insert(db: Session, model):  # noqa: ANN001
    """INSERT that supports ON CONFLICT on both PostgreSQL (prod) and SQLite (tests)."""
    dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    return dialect.insert(model)


def ingest_events(
    db: Session,
    site: SiteRef,
    payload: CollectPayload,
    *,
    user_agent: str | None,
    ip: str | None,
    now: datetime | None = None,
) -> int:
    """Store a batch of events. Returns how many were new (not duplicates)."""
    now = now or datetime.now(UTC)
    screen_width = next((e.screen_width for e in payload.events if e.screen_width), None)
    client = parse_user_agent(user_agent, screen_width)
    country = country_from_ip(ip)  # the IP itself is never stored
    inserted = 0

    for i, ev in enumerate(payload.events):
        ts = now + timedelta(microseconds=i)  # keep the order of events within one batch
        page = parse_page_url(ev.url)

        new_id = db.execute(
            _insert(db, Event)
            .values(
                event_id=ev.event_id,
                site_id=site.id,
                session_key=payload.session_id,
                visitor_id=payload.visitor_id,
                type=ev.type,
                pageview_id=ev.pageview_id,
                path=page.path,
                title=ev.title,
                name=ev.name,
                props=ev.props,
                duration_ms=ev.duration_ms,
                scroll_depth=ev.scroll_depth,
                ts=ts,
                client_ts=ev.client_ts,
            )
            .on_conflict_do_nothing(index_elements=["event_id"])
            .returning(Event.id)
        ).scalar()
        if new_id is None:
            continue  # duplicate delivery: already stored, don't touch the session again
        inserted += 1

        if ev.type == "pageview":
            # First page view of a session decides its source/device/country/entry page.
            src = classify_source(
                ev.referrer, site.domain, page.host, page.utm_source, page.utm_medium
            )
            stmt = _insert(db, VisitSession).values(
                site_id=site.id,
                session_key=payload.session_id,
                visitor_id=payload.visitor_id,
                started_at=ts,
                last_seen_at=ts,
                pageviews=1,
                entry_path=page.path,
                exit_path=page.path,
                source=src.source,
                referrer_domain=src.referrer_domain,
                utm_source=page.utm_source,
                utm_medium=page.utm_medium,
                utm_campaign=page.utm_campaign,
                country=country,
                device=client.device,
                browser=client.browser,
                os=client.os,
                is_suspect_domain=not is_same_site(page.host, site.domain),
            )
            # Later page views in the same session only bump the counters.
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["site_id", "session_key"],
                    set_={
                        "pageviews": VisitSession.pageviews + 1,
                        "exit_path": stmt.excluded.exit_path,
                        "last_seen_at": stmt.excluded.last_seen_at,
                    },
                )
            )
        else:
            # 'leave' and 'custom' events count as activity in the session.
            db.execute(
                update(VisitSession)
                .where(
                    VisitSession.site_id == site.id,
                    VisitSession.session_key == payload.session_id,
                )
                .values(last_seen_at=ts)
            )

    db.commit()
    return inserted
