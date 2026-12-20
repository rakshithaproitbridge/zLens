import type { Summary, SummaryValues } from "../api/types";
import { formatDuration, formatNumber, formatPct, percentChange } from "../lib/format";
import { cx } from "./ui";

export type ChartMetric = "visitors" | "pageviews" | "sessions";

interface Kpi {
  key: keyof SummaryValues;
  label: string;
  format: (v: number | null) => string;
  higherIsBetter: boolean;
  chartMetric?: ChartMetric; // clicking the card plots this metric
  help: string;
}

const KPIS: Kpi[] = [
  { key: "visitors", label: "Unique visitors", format: formatNumber, higherIsBetter: true, chartMetric: "visitors",
    help: "Distinct anonymous visitors (per browser) with a session that started in this period." },
  { key: "pageviews", label: "Page views", format: formatNumber, higherIsBetter: true, chartMetric: "pageviews",
    help: "Every page load or single-page-app route change." },
  { key: "sessions", label: "Sessions", format: formatNumber, higherIsBetter: true, chartMetric: "sessions",
    help: "Visits. A session ends after 30 minutes of inactivity." },
  { key: "avg_time_on_page_s", label: "Avg. time on page", format: formatDuration, higherIsBetter: true,
    help: "Time the page was actually visible, averaged over page views (capped at 30 min each)." },
  { key: "bounce_rate", label: "Bounce rate", format: (v) => formatPct(v), higherIsBetter: false,
    help: "Sessions with exactly one page view ÷ all sessions × 100." },
];

function Delta({ current, previous, higherIsBetter }: { current: number | null; previous: number | null; higherIsBetter: boolean }) {
  const change = percentChange(current, previous);
  if (change === null) return <span className="text-xs text-muted">No previous data</span>;
  if (Math.abs(change) < 0.5) return <span className="text-xs text-ink-2">No change vs previous period</span>;
  const up = change > 0;
  const good = up === higherIsBetter;
  return (
    <span className={cx("text-xs font-medium", good ? "text-good" : "text-bad")}>
      <span aria-hidden="true">{up ? "▲" : "▼"}</span> {Math.abs(change).toFixed(0)}%{" "}
      <span className="font-normal text-ink-2">vs previous period</span>
    </span>
  );
}

export function KpiCards({
  summary,
  metric,
  onMetricChange,
  dimmed,
}: {
  summary: Summary;
  metric: ChartMetric;
  onMetricChange: (m: ChartMetric) => void;
  dimmed?: boolean;
}) {
  return (
    <div className={cx("grid grid-cols-2 gap-3 transition-opacity md:grid-cols-5", dimmed && "opacity-60")}>
      {KPIS.map((kpi) => {
        const current = summary.current[kpi.key];
        const previous = summary.previous[kpi.key];
        const selectable = Boolean(kpi.chartMetric);
        const selected = kpi.chartMetric === metric;
        const body = (
          <>
            <span className="flex items-center gap-1 text-xs font-medium text-ink-2" title={kpi.help}>
              {kpi.label}
              <span aria-hidden="true" className="text-muted">ⓘ</span>
            </span>
            <span className="mt-1 block text-2xl font-semibold text-ink">{kpi.format(current)}</span>
            <span className="mt-1 block">
              <Delta current={current} previous={previous} higherIsBetter={kpi.higherIsBetter} />
            </span>
          </>
        );
        const base = "rounded-xl border bg-surface p-3 text-left";
        return selectable ? (
          <button
            key={kpi.key}
            onClick={() => onMetricChange(kpi.chartMetric!)}
            aria-pressed={selected}
            className={cx(base, "transition-colors hover:border-accent", selected ? "border-accent ring-1 ring-accent" : "border-line")}
          >
            {body}
          </button>
        ) : (
          <div key={kpi.key} className={cx(base, "border-line")}>
            {body}
          </div>
        );
      })}
    </div>
  );
}
