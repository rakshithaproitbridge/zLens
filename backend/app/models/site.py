import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class Site(Base):
    __tablename__ = "sites"

    # Internal id: used in dashboard URLs, never in public snippets.
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Tenant isolation: every dashboard query is scoped by this column.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    # Informational (and used to flag mismatching traffic). NOT a security control.
    domain: Mapped[str] = mapped_column(String(255))
    # Public id embedded in the tracking snippet.
    tracking_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    # True only for the "Demo (simulated data)" site; live events are refused for it.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    owner: Mapped["User"] = relationship(back_populates="sites")  # noqa: F821
