const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat();

/** 1234 -> "1,234"; 12_345 -> "12.3K" */
export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return Math.abs(n) >= 10_000 ? compact.format(n) : whole.format(n);
}

/** Seconds -> "45s", "3m 05s", "1h 02m". null (no data) -> "—". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}m`;
}

export function formatPct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(digits).replace(/\.0$/, "")}%`;
}

// ----------------------------------------------------------------------------- dimensions

let regionNames: Intl.DisplayNames | null = null;
try {
  regionNames = new Intl.DisplayNames(undefined, { type: "region" });
} catch {
  regionNames = null;
}

export function countryName(code: string | null): string {
  if (!code) return "Unknown";
  try {
    return regionNames?.of(code) ?? code;
  } catch {
    return code;
  }
}

/** "IN" -> 🇮🇳 (regional indicator symbols). Unknown -> a globe. */
export function countryFlag(code: string | null): string {
  if (!code || !/^[A-Za-z]{2}$/.test(code)) return "🌐";
  return String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

const SOURCE_LABELS: Record<string, string> = {
  direct: "Direct",
  search: "Search",
  social: "Social",
  referral: "Referral",
};

const DEVICE_LABELS: Record<string, string> = {
  desktop: "Desktop",
  mobile: "Mobile",
  tablet: "Tablet",
  unknown: "Unknown",
};

export const sourceLabel = (v: string | null) => (v ? (SOURCE_LABELS[v] ?? v) : "Unknown");
export const deviceLabel = (v: string | null) => (v ? (DEVICE_LABELS[v] ?? v) : "Unknown");

// ----------------------------------------------------------------------------- time

/** Bucket strings are local wall-clock times from the API, e.g. "2026-12-11T01:00:00". */
function parseLocal(bucket: string): Date {
  return new Date(bucket.length === 10 ? `${bucket}T00:00:00` : bucket);
}

export function formatBucketShort(bucket: string, interval: "hour" | "day"): string {
  const d = parseLocal(bucket);
  return interval === "hour"
    ? d.toLocaleTimeString(undefined, { hour: "numeric" })
    : d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function formatBucketLong(bucket: string, interval: "hour" | "day"): string {
  const d = parseLocal(bucket);
  return interval === "hour"
    ? d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

export function relativeTime(iso: string | null): string {
  if (!iso) return "never";
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86_400)} d ago`;
}

/** Percentage change vs the previous period. null when there is nothing to compare with. */
export function percentChange(current: number | null, previous: number | null): number | null {
  if (current === null || previous === null) return null;
  if (previous === 0) return current === 0 ? 0 : null;
  return ((current - previous) / previous) * 100;
}
