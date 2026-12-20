/**
 * Date-range filter, stored in the URL (?range=30d or ?range=custom&from=..&to=..)
 * so refreshing or sharing a link keeps the same view.
 *
 * Dates are calendar days in the VIEWER's timezone; the browser's IANA zone is sent
 * to the API, which converts the days into a UTC window.
 */

export type Preset = "today" | "yesterday" | "7d" | "30d" | "90d" | "custom";

export interface DateRange {
  preset: Preset;
  from: string; // YYYY-MM-DD, inclusive
  to: string; // YYYY-MM-DD, inclusive
  tz: string;
}

export const PRESETS: { id: Exclude<Preset, "custom">; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "yesterday", label: "Yesterday" },
  { id: "7d", label: "Last 7 days" },
  { id: "30d", label: "Last 30 days" },
  { id: "90d", label: "Last 90 days" },
];

export const MAX_RANGE_DAYS = 366;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function browserTimezone(): string {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return tz && tz !== "Etc/Unknown" ? tz : "UTC";
  } catch {
    return "UTC";
  }
}

/** Format a Date as YYYY-MM-DD using the browser's local calendar. */
export function toYmd(d: Date): string {
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function daysAgo(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return toYmd(d);
}

export function daysBetween(from: string, to: string): number {
  const a = Date.UTC(+from.slice(0, 4), +from.slice(5, 7) - 1, +from.slice(8, 10));
  const b = Date.UTC(+to.slice(0, 4), +to.slice(5, 7) - 1, +to.slice(8, 10));
  return Math.round((b - a) / 86_400_000) + 1;
}

export function resolveRange(params: URLSearchParams): DateRange {
  const tz = browserTimezone();
  const preset = (params.get("range") ?? "7d") as Preset;
  const today = toYmd(new Date());

  switch (preset) {
    case "today":
      return { preset, from: today, to: today, tz };
    case "yesterday":
      return { preset, from: daysAgo(1), to: daysAgo(1), tz };
    case "30d":
      return { preset, from: daysAgo(29), to: today, tz };
    case "90d":
      return { preset, from: daysAgo(89), to: today, tz };
    case "custom": {
      let from = params.get("from") ?? "";
      let to = params.get("to") ?? "";
      if (DATE_RE.test(from) && DATE_RE.test(to)) {
        if (from > to) [from, to] = [to, from];
        return { preset, from, to, tz };
      }
      break; // invalid custom range -> fall back to the default
    }
  }
  return { preset: "7d", from: daysAgo(6), to: today, tz };
}

export function describeRange(range: DateRange): string {
  const preset = PRESETS.find((p) => p.id === range.preset);
  if (preset) return preset.label;
  const fmt = (s: string) =>
    new Date(`${s}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return range.from === range.to ? fmt(range.from) : `${fmt(range.from)} – ${fmt(range.to)}`;
}
