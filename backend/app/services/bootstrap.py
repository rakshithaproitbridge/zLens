"""Startup tasks.

The reviewer account is created from environment variables so that:
  - no password ever appears in source code or git, and
  - it works on Render's free tier, which has no shell to run setup commands.
Changing REVIEWER_PASSWORD and redeploying rotates the password.
"""
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User
from app.services.security import hash_password, verify_password

log = logging.getLogger("zlens.bootstrap")


def ensure_reviewer_account(db: Session) -> User | None:
    settings = get_settings()
    email = settings.reviewer_email.strip().lower()
    password = settings.reviewer_password
    if not email or not password:
        log.info("Reviewer account not configured; skipping.")
        return None
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        log.warning("REVIEWER_PASSWORD must be 8-72 bytes; reviewer account not created.")
        return None

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, password_hash=hash_password(password))
        db.add(user)
        log.info("Reviewer account created.")
    elif not verify_password(password, user.password_hash):
        user.password_hash = hash_password(password)
        log.info("Reviewer account password updated from environment.")
    try:
        db.commit()
    except IntegrityError:  # another worker created it at the same moment
        db.rollback()
        user = db.scalar(select(User).where(User.email == email))
    return user
