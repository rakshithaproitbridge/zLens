"""Analytics queries.

How dates work (the most important idea in this file)
------------------------------------------------------
* Every timestamp is stored in UTC (`timestamptz`).
* The dashboard sends `from`, `to` (calendar dates, inclusive) and `tz`
  (the viewer's IANA timezone, e.g. "Asia/Kolkata").
* We convert that into a half-open UTC window  [start_utc, end_utc):
      start_utc = from 00:00 in tz      end_utc = (to + 1 day) 00:00 in tz
  Half-open (>= start AND < end) means an event at exactly midnight is counted once.
* For charts, `ts AT TIME ZONE :tz` turns a UTC instant into the viewer's local
  wall-clock time, and `date_trunc('day', …)` groups it into local days.
* `generate_series` produces every bucket in the range, and a LEFT JOIN fills
  days with no traffic with 0, so charts have no gaps.

Metric definitions (also in the README)
---------------------------------------
* Page views      = number of `pageview` events in the window.
* Sessions        = sessions that STARTED in the window.
* Unique visitors = distinct visitor ids among those sessions.
* Bounce rate     = sessions with exactly 1 page view / sessions x 100 (None if no sessions).
* Time on page    = per page view, the largest visible time reported (capped at 30 min),
                    averaged over page views.
* Traffic source, device, browser, OS, country come from the session's first page view.

All SQL is parameterised (`:name` placeholders) — user input is never pasted into SQL.
Column names for breakdowns come from a fixed whitelist, never from the request.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

TIME_ON_PAGE_CAP_MS = 30 * 60 * 1000


@dataclass(frozen=True)
class Window:
    """A date range resolved into UTC instants and local chart buckets."""

    from_date: date
    to_date: date
    tz: str
    start_utc: datetime
    end_utc: datetime
    interval: str  # "hour" or "day"

    @classmethod
    def build(cls, from_date: date, to_date: date, tz: str, interval: str | None = None) -> "Window":
        zone = ZoneInfo(tz)
        # Local midnights, converted to real UTC instants. (Convert explicitly: Python
        # subtracts two datetimes sharing one tzinfo by wall-clock, ignoring DST.)
        start = datetime.combine(from_date, time.min, tzinfo=zone).astimezone(UTC)
        end = datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
        if interval is None:
            interval = "hour" if from_date == to_date else "day"
        return cls(from_date, to_date, tz, start, end, interval)

    @property
    def days(self) -> int:
        return (self.to_date - self.from_date).days + 1

    def previous(self) -> "Window":
        """The same-length period immediately before (for '↑ 12% vs previous period')."""
        prev_to = self.from_date - timedelta(days=1)
        prev_from = prev_to - timedelta(days=self.days - 1)
        return Window.build(prev_from, prev_to, self.tz, self.interval)

    def params(self, site_id: uuid.UUID) -> dict:
        return {"site_id": site_id, "start": self.start_utc, "end": self.end_utc}


# --------------------------------------------------------------------------- summary

_SESSIONS_SQL = text("""
    SELECT count(*)                                     AS sessions,
           count(DISTINCT visitor_id)                   AS visitors,
           count(*) FILTER (WHERE pageviews = 1)        AS bounced,
           avg(EXTRACT(EPOCH FROM (last_seen_at - started_at))) AS avg_session_s
    FROM visit_sessions
    WHERE site_id = :site_id AND started_at >= :start AND started_at < :end
""")

_PAGEVIEWS_SQL = text("""
    SELECT count(*) AS pageviews
    FROM events
    WHERE site_id = :site_id AND type = 'pageview' AND ts >= :start AND ts < :end
""")

# One page view can report 'leave' several times (each time the tab is hidden);
# take the largest per page view, cap it, then average across page views.
_TIME_ON_PAGE_SQL = text("""
    SELECT avg(per_view.ms) AS avg_ms
    FROM (
        SELECT LEAST(max(duration_ms), :cap) AS ms
        FROM events
        WHERE site_id = :site_id AND type = 'leave'
          AND ts >= :start AND ts < :end AND duration_ms IS NOT NULL
        GROUP BY pageview_id
    ) AS per_view
""")


def _pct(part: int | float, whole: int | float) -> float | None:
    return round(100.0 * part / whole, 1) if whole else None


def summary(db: Session, site_id: uuid.UUID, w: Window) -> dict:
    p = w.params(site_id)
    s = db.execute(_SESSIONS_SQL, p).one()
    pageviews = db.execute(_PAGEVIEWS_SQL, p).scalar_one()
    avg_ms = db.execute(_TIME_ON_PAGE_SQL, {**p, "cap": TIME_ON_PAGE_CAP_MS}).scalar()
    return {
        "visitors": s.visitors,
        "sessions": s.sessions,
        "pageviews": pageviews,
        "bounce_rate": _pct(s.bounced, s.sessions),
        "avg_time_on_page_s": round(float(avg_ms) / 1000, 1) if avg_ms is not None else None,
        "avg_session_duration_s": round(float(s.avg_session_s), 1) if s.avg_session_s is not None else None,
        "pages_per_session": round(pageviews / s.sessions, 2) if s.sessions else None,
    }


# --------------------------------------------------------------------------- time series

_TIMESERIES_SQL = text("""
    WITH buckets AS (
        -- every local hour/day in the range, so empty periods still appear
        SELECT generate_series(
                   CAST(:first_bucket AS timestamp),
                   CAST(:last_bucket  AS timestamp),
                   CAST(:step AS interval)) AS bucket
    ),
    pv AS (
        SELECT date_trunc(:unit, ts AT TIME ZONE :tz) AS bucket, count(*) AS pageviews
        FROM events
        WHERE site_id = :site_id AND type = 'pageview' AND ts >= :start AND ts < :end
        GROUP BY 1
    ),
    ss AS (
        SELECT date_trunc(:unit, started_at AT TIME ZONE :tz) AS bucket,
               count(*) AS sessions,
               count(DISTINCT visitor_id) AS visitors
        FROM visit_sessions
        WHERE site_id = :site_id AND started_at >= :start AND started_at < :end
        GROUP BY 1
    )
    SELECT b.bucket,
           COALESCE(pv.pageviews, 0) AS pageviews,
           COALESCE(ss.sessions, 0)  AS sessions,
           COALESCE(ss.visitors, 0)  AS visitors
    FROM buckets b
    LEFT JOIN pv ON pv.bucket = b.bucket
    LEFT JOIN ss ON ss.bucket = b.bucket
    ORDER BY b.bucket
""")


def timeseries(db: Session, site_id: uuid.UUID, w: Window) -> list[dict]:
    first = datetime.combine(w.from_date, time.min)  # local, no timezone attached
    if w.interval == "hour":
        last = datetime.combine(w.to_date, time(23, 0))
        step = "1 hour"
    else:
        last = datetime.combine(w.to_date, time.min)
        step = "1 day"
    rows = db.execute(
        _TIMESERIES_SQL,
        {
            **w.params(site_id),
            "tz": w.tz,
            "unit": w.interval,
            "step": step,
            "first_bucket": first,
            "last_bucket": last,
        },
    ).all()
    return [
        {
            "bucket": r.bucket.isoformat(),
            "pageviews": r.pageviews,
            "sessions": r.sessions,
            "visitors": r.visitors,
        }
        for r in rows
    ]


# --------------------------------------------------------------------------- breakdowns

# Whitelist: request value -> SQL column. Never interpolate user input into SQL.
BREAKDOWN_COLUMNS: dict[str, str] = {
    "source": "source",
    "referrer": "referrer_domain",
    "device": "device",
    "browser": "browser",
    "os": "os",
    "country": "country",
    "entry_page": "entry_path",
    "utm_campaign": "utm_campaign",
}
# For these, a NULL just means "not applicable" (e.g. direct traffic has no referrer).
_SKIP_NULLS = {"referrer", "utm_campaign"}


def breakdown(db: Session, site_id: uuid.UUID, w: Window, dimension: str, limit: int = 10) -> list[dict]:
    column = BREAKDOWN_COLUMNS[dimension]  # KeyError impossible: validated by the router
    where_extra = f"AND {column} IS NOT NULL" if dimension in _SKIP_NULLS else ""
    sql = text(f"""
        SELECT {column}                               AS value,
               count(*)                               AS sessions,
               count(DISTINCT visitor_id)             AS visitors,
               count(*) FILTER (WHERE pageviews = 1)  AS bounced
        FROM visit_sessions
        WHERE site_id = :site_id AND started_at >= :start AND started_at < :end {where_extra}
        GROUP BY 1
        ORDER BY sessions DESC, value NULLS LAST
        LIMIT :limit
    """)
    rows = db.execute(sql, {**w.params(site_id), "limit": limit}).all()
    total = db.execute(_SESSIONS_SQL, w.params(site_id)).one().sessions
    return [
        {
            "value": r.value,  # None for country means "Unknown"
            "sessions": r.sessions,
            "visitors": r.visitors,
            "pct": _pct(r.sessions, total),
            "bounce_rate": _pct(r.bounced, r.sessions),
        }
        for r in rows
    ]


# --------------------------------------------------------------------------- pages

_PAGES_SQL = text("""
    WITH views AS (
        SELECT path, count(*) AS pageviews, count(DISTINCT visitor_id) AS visitors
        FROM events
        WHERE site_id = :site_id AND type = 'pageview' AND ts >= :start AND ts < :end
        GROUP BY path
    ),
    per_view AS (            -- one row per page view: its largest time + deepest scroll
        SELECT min(path)                         AS path,
               LEAST(max(duration_ms), :cap)     AS ms,
               max(scroll_depth)                 AS scroll
        FROM events
        WHERE site_id = :site_id AND type = 'leave' AND ts >= :start AND ts < :end
        GROUP BY pageview_id
    ),
    engagement AS (
        SELECT path, avg(ms) AS avg_ms, avg(scroll) AS avg_scroll
        FROM per_view GROUP BY path
    )
    SELECT v.path, v.pageviews, v.visitors, e.avg_ms, e.avg_scroll
    FROM views v LEFT JOIN engagement e ON e.path = v.path
    ORDER BY v.pageviews DESC, v.path
    LIMIT :limit
""")


def pages(db: Session, site_id: uuid.UUID, w: Window, limit: int = 20) -> list[dict]:
    rows = db.execute(
        _PAGES_SQL, {**w.params(site_id), "cap": TIME_ON_PAGE_CAP_MS, "limit": limit}
    ).all()
    return [
        {
            "path": r.path,
            "pageviews": r.pageviews,
            "visitors": r.visitors,
            "avg_time_s": round(float(r.avg_ms) / 1000, 1) if r.avg_ms is not None else None,
            "avg_scroll_pct": round(float(r.avg_scroll)) if r.avg_scroll is not None else None,
        }
        for r in rows
    ]


# --------------------------------------------------------------------------- scroll depth (P1)

_SCROLL_SQL = text("""
    WITH per_view AS (
        SELECT max(scroll_depth) AS depth
        FROM events
        WHERE site_id = :site_id AND type = 'leave' AND ts >= :start AND ts < :end
          AND scroll_depth IS NOT NULL
        GROUP BY pageview_id
    )
    SELECT count(*)                              AS total,
           count(*) FILTER (WHERE depth >= 25)  AS d25,
           count(*) FILTER (WHERE depth >= 50)  AS d50,
           count(*) FILTER (WHERE depth >= 75)  AS d75,
           count(*) FILTER (WHERE depth >= 100) AS d100,
           avg(depth)                            AS avg_depth
    FROM per_view
""")


def scroll_depth(db: Session, site_id: uuid.UUID, w: Window) -> dict:
    r = db.execute(_SCROLL_SQL, w.params(site_id)).one()
    return {
        "pageviews_measured": r.total,
        "avg_depth_pct": round(float(r.avg_depth)) if r.avg_depth is not None else None,
        "reached": [
            {"depth": d, "pageviews": n, "pct": _pct(n, r.total)}
            for d, n in ((25, r.d25), (50, r.d50), (75, r.d75), (100, r.d100))
        ],
    }


# --------------------------------------------------------------------------- custom events (P1)

_EVENTS_SQL = text("""
    SELECT name, count(*) AS count, count(DISTINCT visitor_id) AS visitors
    FROM events
    WHERE site_id = :site_id AND type = 'custom' AND ts >= :start AND ts < :end
    GROUP BY name
    ORDER BY count DESC, name
    LIMIT :limit
""")


def custom_events(db: Session, site_id: uuid.UUID, w: Window, limit: int = 50) -> list[dict]:
    rows = db.execute(_EVENTS_SQL, {**w.params(site_id), "limit": limit}).all()
    return [{"name": r.name, "count": r.count, "visitors": r.visitors} for r in rows]
