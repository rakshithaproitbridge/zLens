"""Shape of the JSON the tracking SDK sends to POST /api/collect.

Anything that doesn't match is rejected with 400 before touching the database.
Over-long free text (titles, URLs) is truncated rather than rejected, because long
titles are legitimate and we don't want to lose the page view.
"""
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_EVENTS_PER_BATCH = 20
MAX_PROPS_JSON_BYTES = 1024

# Visitor/session ids come from the SDK (crypto.randomUUID), but accept any short token.
_ID_PATTERN = r"^[A-Za-z0-9-]{8,36}$"


def _truncate(value: str | None, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) else value


class CollectEvent(BaseModel):
    event_id: uuid.UUID
    type: Literal["pageview", "leave", "custom"]
    pageview_id: uuid.UUID | None = None
    url: str = Field(min_length=1, max_length=4096)
    title: str | None = None
    referrer: str | None = None
    screen_width: int | None = Field(default=None, ge=0, le=20000)
    duration_ms: int | None = Field(default=None, ge=0)
    scroll_depth: int | None = Field(default=None, ge=0, le=100)
    name: str | None = Field(default=None, pattern=r"^[\w .:/-]{1,100}$")
    props: dict[str, str | int | float | bool | None] | None = None
    client_ts: datetime | None = None

    @field_validator("title")
    @classmethod
    def cap_title(cls, v: str | None) -> str | None:
        return _truncate(v, 512)

    @field_validator("referrer")
    @classmethod
    def cap_referrer(cls, v: str | None) -> str | None:
        return _truncate(v, 2048)

    @field_validator("duration_ms")
    @classmethod
    def cap_duration(cls, v: int | None) -> int | None:
        return None if v is None else min(v, 24 * 3600 * 1000)

    @field_validator("props")
    @classmethod
    def small_props(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        if len(v) > 10 or any(len(k) > 40 for k in v):
            raise ValueError("props: max 10 keys, key length <= 40")
        if len(json.dumps(v)) > MAX_PROPS_JSON_BYTES:
            raise ValueError("props too large")
        return v

    @model_validator(mode="after")
    def type_specific_fields(self) -> "CollectEvent":
        if self.type == "custom" and not self.name:
            raise ValueError("custom events need a name")
        if self.type in ("pageview", "leave") and self.pageview_id is None:
            raise ValueError(f"{self.type} events need a pageview_id")
        return self


class CollectPayload(BaseModel):
    tracking_id: str = Field(pattern=r"^zl_[A-Za-z0-9]{12}$")
    visitor_id: str = Field(pattern=_ID_PATTERN)
    session_id: str = Field(pattern=_ID_PATTERN)
    events: list[CollectEvent] = Field(min_length=1, max_length=MAX_EVENTS_PER_BATCH)
