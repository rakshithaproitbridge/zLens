import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.services.sites import normalise_domain


class _DomainMixin(BaseModel):
    @field_validator("domain", check_fields=False)
    @classmethod
    def valid_domain(cls, v: str | None) -> str | None:
        return None if v is None else normalise_domain(v)

    @field_validator("name", check_fields=False)
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        return v


class SiteCreate(_DomainMixin):
    name: str = Field(max_length=100)
    domain: str = Field(max_length=255)


class SiteUpdate(_DomainMixin):
    name: str | None = Field(default=None, max_length=100)
    domain: str | None = Field(default=None, max_length=255)


class SiteOut(BaseModel):
    id: uuid.UUID
    name: str
    domain: str
    tracking_id: str
    is_demo: bool
    created_at: datetime
    last_event_at: datetime | None
    snippet: str
