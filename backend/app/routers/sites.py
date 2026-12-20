from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import CurrentUser, DbSession, OwnedSite
from app.models import Site, VisitSession
from app.schemas.site import SiteCreate, SiteOut, SiteUpdate
from app.services.demo import create_or_refresh_demo_site
from app.services.ingest import RateLimiter
from app.services.sites import build_snippet, generate_tracking_id

router = APIRouter(prefix="/api/sites", tags=["sites"])

# Generating demo data writes thousands of rows; allow a few regenerations per minute per user.
demo_rate_limiter = RateLimiter(limit=3, window_seconds=60)


def _base_url(request: Request) -> str:
    """Prefer the configured public URL; fall back to the URL the request came in on."""
    return get_settings().public_base_url or str(request.base_url).rstrip("/")


def _to_out(site: Site, last_event_at: datetime | None, base_url: str) -> SiteOut:
    return SiteOut(
        id=site.id,
        name=site.name,
        domain=site.domain,
        tracking_id=site.tracking_id,
        is_demo=site.is_demo,
        created_at=site.created_at,
        last_event_at=last_event_at,
        snippet=build_snippet(base_url, site.tracking_id),
    )


def _last_event_at(db: DbSession, site: Site) -> datetime | None:
    return db.scalar(
        select(func.max(VisitSession.last_seen_at)).where(VisitSession.site_id == site.id)
    )


@router.get("", response_model=list[SiteOut])
def list_sites(request: Request, user: CurrentUser, db: DbSession) -> list[SiteOut]:
    # One query: each site the user owns + the time of its most recent activity.
    last_seen = (
        select(VisitSession.site_id, func.max(VisitSession.last_seen_at).label("last"))
        .group_by(VisitSession.site_id)
        .subquery()
    )
    rows = db.execute(
        select(Site, last_seen.c.last)
        .outerjoin(last_seen, last_seen.c.site_id == Site.id)
        .where(Site.owner_id == user.id)
        .order_by(Site.is_demo, Site.created_at)
    ).all()
    base = _base_url(request)
    return [_to_out(site, last, base) for site, last in rows]


@router.post("", response_model=SiteOut, status_code=status.HTTP_201_CREATED)
def create_site(body: SiteCreate, request: Request, user: CurrentUser, db: DbSession) -> SiteOut:
    site = Site(
        owner_id=user.id,
        name=body.name,
        domain=body.domain,
        tracking_id=generate_tracking_id(db),
    )
    db.add(site)
    db.commit()
    return _to_out(site, None, _base_url(request))


@router.post("/demo", response_model=SiteOut)
def create_demo_site(request: Request, user: CurrentUser, db: DbSession) -> SiteOut:
    """Create (or regenerate) this user's "Demo (simulated data)" site with 30 days of
    generated traffic. Only the user's own demo site is touched; real sites never are."""
    if not demo_rate_limiter.allow(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Please wait a minute before regenerating demo data.")
    site = create_or_refresh_demo_site(db, user)
    return _to_out(site, _last_event_at(db, site), _base_url(request))


@router.get("/{site_id}", response_model=SiteOut)
def get_site(site: OwnedSite, request: Request, db: DbSession) -> SiteOut:
    return _to_out(site, _last_event_at(db, site), _base_url(request))


@router.patch("/{site_id}", response_model=SiteOut)
def update_site(body: SiteUpdate, site: OwnedSite, request: Request, db: DbSession) -> SiteOut:
    # Changing the domain keeps all history: data is linked to site.id, not the domain.
    if body.name is not None:
        site.name = body.name
    if body.domain is not None:
        site.domain = body.domain
    db.commit()
    return _to_out(site, _last_event_at(db, site), _base_url(request))


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site(site: OwnedSite, db: DbSession) -> None:
    # ON DELETE CASCADE removes the site's sessions and events in the database.
    db.delete(site)
    db.commit()
