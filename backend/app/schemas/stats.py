from pydantic import BaseModel


class RangeOut(BaseModel):
    from_date: str
    to_date: str
    tz: str
    interval: str


class SummaryValues(BaseModel):
    visitors: int
    sessions: int
    pageviews: int
    bounce_rate: float | None
    avg_time_on_page_s: float | None
    avg_session_duration_s: float | None
    pages_per_session: float | None


class SummaryOut(BaseModel):
    range: RangeOut
    current: SummaryValues
    previous: SummaryValues  # same-length period just before, for trend arrows


class TimeseriesPoint(BaseModel):
    bucket: str  # local time in the requested timezone, ISO format
    pageviews: int
    sessions: int
    visitors: int


class TimeseriesOut(BaseModel):
    range: RangeOut
    points: list[TimeseriesPoint]


class BreakdownRow(BaseModel):
    value: str | None  # None = Unknown (country) / not set
    sessions: int
    visitors: int
    pct: float | None
    bounce_rate: float | None


class BreakdownOut(BaseModel):
    range: RangeOut
    dimension: str
    rows: list[BreakdownRow]


class PageRow(BaseModel):
    path: str
    pageviews: int
    visitors: int
    avg_time_s: float | None
    avg_scroll_pct: int | None


class PagesOut(BaseModel):
    range: RangeOut
    rows: list[PageRow]


class ScrollLevel(BaseModel):
    depth: int
    pageviews: int
    pct: float | None


class ScrollOut(BaseModel):
    range: RangeOut
    pageviews_measured: int
    avg_depth_pct: int | None
    reached: list[ScrollLevel]


class CustomEventRow(BaseModel):
    name: str
    count: int
    visitors: int


class CustomEventsOut(BaseModel):
    range: RangeOut
    rows: list[CustomEventRow]
