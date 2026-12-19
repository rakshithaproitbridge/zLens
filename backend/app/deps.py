"""Shared FastAPI dependencies — including the tenant-isolation gate."""
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Site, User
from app.services.security import decode_access_token

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(request: Request, db: DbSession) -> User:
    """Read the login cookie, verify the JWT, and load the user. 401 otherwise."""
    token = request.cookies.get(get_settings().cookie_name)
    user_id = decode_access_token(token) if token else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_owned_site(site_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Site:
    """Load a site ONLY if the logged-in user owns it.

    Every route with a {site_id} uses this. Someone else's site returns 404 (not 403),
    so outsiders cannot even learn that the id exists.
    """
    site = db.scalar(select(Site).where(Site.id == site_id, Site.owner_id == user.id))
    if site is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Site not found")
    return site


OwnedSite = Annotated[Site, Depends(get_owned_site)]
