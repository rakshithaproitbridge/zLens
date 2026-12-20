// Types mirror the backend Pydantic schemas (backend/app/schemas/*.py).

export interface User {
  id: string;
  email: string;
}

export interface Site {
  id: string; // internal UUID: used in dashboard URLs and API calls
  name: string;
  domain: string;
  tracking_id: string; // public id embedded in the snippet (never used for API calls)
  is_demo: boolean;
  created_at: string;
  last_event_at: string | null;
  snippet: string;
}

export interface RangeInfo {
  from_date: string;
  to_date: string;
  tz: string;
  interval: "hour" | "day";
}

export interface SummaryValues {
  visitors: number;
  sessions: number;
  pageviews: number;
  bounce_rate: number | null;
  avg_time_on_page_s: number | null;
  avg_session_duration_s: number | null;
  pages_per_session: number | null;
}

export interface Summary {
  range: RangeInfo;
  current: SummaryValues;
  previous: SummaryValues;
}

export interface TimeseriesPoint {
  bucket: string; // local time in the requested timezone (no offset)
  pageviews: number;
  sessions: number;
  visitors: number;
}

export interface Timeseries {
  range: RangeInfo;
  points: TimeseriesPoint[];
}

export type Dimension =
  | "source"
  | "referrer"
  | "device"
  | "browser"
  | "os"
  | "country"
  | "entry_page"
  | "utm_campaign";

export interface BreakdownRow {
  value: string | null;
  sessions: number;
  visitors: number;
  pct: number | null;
  bounce_rate: number | null;
}

export interface Breakdown {
  range: RangeInfo;
  dimension: Dimension;
  rows: BreakdownRow[];
}

export interface PageRow {
  path: string;
  pageviews: number;
  visitors: number;
  avg_time_s: number | null;
  avg_scroll_pct: number | null;
}

export interface Pages {
  range: RangeInfo;
  rows: PageRow[];
}

export interface Scroll {
  range: RangeInfo;
  pageviews_measured: number;
  avg_depth_pct: number | null;
  reached: { depth: number; pageviews: number; pct: number | null }[];
}

export interface FunnelStep {
  name: string; // "visit" for the first step, otherwise the custom event name
  label: string;
  sessions: number;
  conversion_from_previous_pct: number | null;
  dropoff_sessions: number;
  dropoff_pct: number | null;
}

export interface Funnel {
  range: RangeInfo;
  steps: FunnelStep[];
  total_sessions: number;
  completed_sessions: number;
  overall_conversion_pct: number | null;
}

export interface CustomEvents {
  range: RangeInfo;
  rows: { name: string; count: number; visitors: number }[];
}
