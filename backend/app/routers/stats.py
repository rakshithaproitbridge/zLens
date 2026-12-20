"""Dashboard statistics. Every route is scoped to a site the current user owns (OwnedSite)."""
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.deps import DbSession, OwnedSite
from app.schemas.stats import (
    BreakdownOut,
    CustomEventsOut,
    FunnelOut,
    PagesOut,
    RangeOut,
    ScrollOut,
    SummaryOut,
    TimeseriesOut,
)
from app.services import funnel as funnel_service
from app.services import stats
from app.services.stats import BREAKDOWN_COLUMNS, Window

router = APIRouter(prefix="/api/sites/{site_id}/stats", tags=["stats"])

MAX_RANGE_DAYS = 366
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT


@lru_cache(maxsize=1)
def _timezones_by_lowercase() -> dict[str, str]:
    """{'asia/kolkata': 'Asia/Kolkata', ...} built once from the official IANA list."""
    return {name.lower(): name for name in available_timezones() | {"UTC"}}


def normalise_timezone(raw: str) -> str:
    """Return the canonical IANA name, forgiving stray spaces, quotes and letter case.

    Timezone names are case-sensitive on Linux (production) but not on Windows,
    so matching against the official list keeps behaviour identical everywhere.
    Raises ValueError for anything that isn't a real timezone (e.g. 'IST').
    """
    cleaned = raw.strip().strip("\"'").strip()
    canonical = _timezones_by_lowercase().get(cleaned.lower())
    if canonical is None:
        raise ValueError(cleaned)
    return canonical


def get_window(
    from_: Annotated[date | None, Query(alias="from", description="First day, inclusive (YYYY-MM-DD)")] = None,
    to: Annotated[date | None, Query(description="Last day, inclusive (YYYY-MM-DD)")] = None,
    tz: Annotated[str, Query(description="IANA timezone of the viewer, e.g. Asia/Kolkata")] = "UTC",
    interval: Annotated[Literal["hour", "day"] | None, Query()] = None,
) -> Window:
    """Validate the date-range query parameters shared by all stats endpoints."""
    try:
        tz = normalise_timezone(tz)
    except ValueError:
        shown = tz.strip()[:64]
        raise HTTPException(
            _422, f"Unknown timezone '{shown}'. Use an IANA name such as Asia/Kolkata or UTC."
        )
    zone = ZoneInfo(tz)

    today = datetime.now(zone).date()
    to = to or today
    from_ = from_ or (to - timedelta(days=6))  # default: last 7 days
    if from_ > to:
        raise HTTPException(_422, "'from' must be on or before 'to'")
    if (to - from_).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(_422, f"Range is limited to {MAX_RANGE_DAYS} days")
    if interval == "hour" and (to - from_).days + 1 > 7:
        raise HTTPException(_422, "Hourly charts are limited to 7 days")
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


@router.get("/funnel", response_model=FunnelOut)
def get_funnel(
    site: OwnedSite,
    w: Win,
    db: DbSession,
    steps: Annotated[
        str | None,
        Query(description="Comma-separated custom event names, in order. Default: add_to_cart,checkout_click"),
    ] = None,
) -> dict:
    """Sessions that visited, then performed each event step in order, within the same session."""
    try:
        step_names = funnel_service.parse_steps(steps)
    except ValueError as exc:
        raise HTTPException(_422, str(exc))
    return {"range": _range(w), **funnel_service.funnel(db, site.id, w, step_names)}
