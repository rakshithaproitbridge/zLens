import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BigIntPK, utcnow


class VisitSession(Base):
    """One row per visitor session (a 'visit'). Named to avoid confusion with login sessions.

    Visit-level attributes (source, device, country, entry page) live here once,
    so bounce rate and breakdowns are simple GROUP BYs on this table.
    """

    __tablename__ = "visit_sessions"
    __table_args__ = (
        UniqueConstraint("site_id", "session_key", name="uq_visit_sessions_site_session"),
        Index("ix_visit_sessions_site_started", "site_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="CASCADE")
    )
    session_key: Mapped[str] = mapped_column(String(36))
    visitor_id: Mapped[str] = mapped_column(String(36))

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    pageviews: Mapped[int] = mapped_column(Integer, default=0)  # bounce == (pageviews == 1)

    entry_path: Mapped[str | None] = mapped_column(String(2048))
    exit_path: Mapped[str | None] = mapped_column(String(2048))

    source: Mapped[str] = mapped_column(String(16), default="direct")
    referrer_domain: Mapped[str | None] = mapped_column(String(255))
    utm_source: Mapped[str | None] = mapped_column(String(255))
    utm_medium: Mapped[str | None] = mapped_column(String(255))
    utm_campaign: Mapped[str | None] = mapped_column(String(255))

    country: Mapped[str | None] = mapped_column(String(2))  # NULL means "Unknown"
    device: Mapped[str] = mapped_column(String(16), default="unknown")
    browser: Mapped[str] = mapped_column(String(64), default="Unknown")
    os: Mapped[str] = mapped_column(String(64), default="Unknown")

    is_suspect_domain: Mapped[bool] = mapped_column(Boolean, default=False)
