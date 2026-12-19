"""Dashboard statistics. Every route is scoped to a site the current user owns (OwnedSite)."""
import re
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.deps import DbSession, OwnedSite
from app.schemas.stats import (
    BreakdownOut,
    CustomEventsOut,
    PagesOut,
    RangeOut,
    ScrollOut,
    SummaryOut,
    TimeseriesOut,
)
from app.services import stats
from app.services.stats import BREAKDOWN_COLUMNS, Window

router = APIRouter(prefix="/api/sites/{site_id}/stats", tags=["stats"])

MAX_RANGE_DAYS = 366
_TZ_RE = re.compile(r"^[A-Za-z0-9_+\-/]{1,64}$")


def get_window(
    from_: Annotated[date | None, Query(alias="from", description="First day, inclusive (YYYY-MM-DD)")] = None,
    to: Annotated[date | None, Query(description="Last day, inclusive (YYYY-MM-DD)")] = None,
    tz: Annotated[str, Query(description="IANA timezone of the viewer, e.g. Asia/Kolkata")] = "UTC",
    interval: Annotated[Literal["hour", "day"] | None, Query()] = None,
) -> Window:
    """Validate the date-range query parameters shared by all stats endpoints."""
    try:
        if not _TZ_RE.match(tz):
            raise ValueError
        zone = ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown timezone")

    today = datetime.now(zone).date()
    to = to or today
    from_ = from_ or (to - timedelta(days=6))  # default: last 7 days
    if from_ > to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "'from' must be on or before 'to'")
    if (to - from_).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Range is limited to {MAX_RANGE_DAYS} days")
    if interval == "hour" and (to - from_).days + 1 > 7:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Hourly charts are limited to 7 days")
    return Window.build(from_, to, tz, interval)


Win = Annotated[Window, Depends(get_window)]


def _range(w: Window) -> RangeOut:
    return RangeOut(from_date=w.from_date.isoformat(), to_date=w.to_date.isoformat(), tz=w.tz, interval=w.interval)


@router.get("/summary", response_model=SummaryOut)
def get_summary(site: OwnedSite, w: Win, db: DbSession) -> dict:
    return {
        "range": _range(w),
        "current": stats.summary(db, site.id, w),
        "previous": stats.summary(db, site.id, w.previous()),
    }


@router.get("/timeseries", response_model=TimeseriesOut)
def get_timeseries(site: OwnedSite, w: Win, db: DbSession) -> dict:
    return {"range": _range(w), "points": stats.timeseries(db, site.id, w)}


@router.get("/breakdown", response_model=BreakdownOut)
def get_breakdown(
    site: OwnedSite,
    w: Win,
    db: DbSession,
    dimension: Annotated[Literal[tuple(BREAKDOWN_COLUMNS)], Query()],  # type: ignore[valid-type]
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> dict:
    return {
        "range": _range(w),
        "dimension": dimension,
        "rows": stats.breakdown(db, site.id, w, dimension, limit),
    }


@router.get("/pages", response_model=PagesOut)
def get_pages(
    site: OwnedSite, w: Win, db: DbSession, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> dict:
    return {"range": _range(w), "rows": stats.pages(db, site.id, w, limit)}


@router.get("/scroll", response_model=ScrollOut)
def get_scroll(site: OwnedSite, w: Win, db: DbSession) -> dict:
    return {"range": _range(w), **stats.scroll_depth(db, site.id, w)}


@router.get("/events", response_model=CustomEventsOut)
def get_custom_events(
    site: OwnedSite, w: Win, db: DbSession, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> dict:
    return {"range": _range(w), "rows": stats.custom_events(db, site.id, w, limit)}
