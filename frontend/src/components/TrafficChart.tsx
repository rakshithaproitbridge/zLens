import { useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import type { Timeseries } from "../api/types";
import { formatBucketLong, formatBucketShort, formatNumber } from "../lib/format";
import type { ChartMetric } from "./KpiCards";
import { cx } from "./ui";

const METRIC_LABEL: Record<ChartMetric, string> = {
  visitors: "Unique visitors",
  pageviews: "Page views",
  sessions: "Sessions",
};

/**
 * One metric over time (chosen by clicking a KPI card) on a single axis.
 * Visitors and page views have very different scales, so they are never
 * plotted together on two y-axes.
 */
export function TrafficChart({ data, metric, dimmed }: { data: Timeseries; metric: ChartMetric; dimmed?: boolean }) {
  const [asTable, setAsTable] = useState(false);
  const interval = data.range.interval;
  const points = data.points;
  const total = points.reduce((sum, p) => sum + p[metric], 0);
  // Page views and sessions add up correctly across days. Daily unique visitors do NOT:
  // someone visiting on Monday and Friday is one unique visitor but appears in both days.
  // So for visitors the sum is labelled for what it is (the true unique count is the KPI card).
  const totalLabel =
    metric === "visitors" ? `sum of daily visitors ${formatNumber(total)}` : `total ${formatNumber(total)}`;

  function TooltipBox({ active, payload }: TooltipContentProps<number, string>) {
    if (!active || !payload?.length) return null;
    const p = payload[0].payload as Timeseries["points"][number];
    return (
      <div className="rounded-lg border border-line bg-surface px-3 py-2 text-sm shadow-md">
        <p className="text-xs text-ink-2">{formatBucketLong(p.bucket, interval)}</p>
        <p className="mt-0.5 flex items-center gap-2 text-ink">
          <span className="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
          <span className="font-semibold">{formatNumber(p[metric])}</span> {METRIC_LABEL[metric].toLowerCase()}
        </p>
      </div>
    );
  }

  return (
    <section className={cx("rounded-xl border border-line bg-surface transition-opacity", dimmed && "opacity-60")}>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">
          {METRIC_LABEL[metric]}{" "}
          <span className="font-normal text-ink-2">
            · {interval === "hour" ? "by hour" : "by day"} · {totalLabel}
          </span>
        </h2>
        <button
          onClick={() => setAsTable((t) => !t)}
          className="text-xs font-medium text-accent underline-offset-2 hover:underline"
        >
          {asTable ? "Show chart" : "Show as table"}
        </button>
      </header>
      <div className="p-2 sm:p-4">
        {asTable ? (
          <div className="max-h-72 overflow-y-auto">
            <table className="tabular w-full text-sm">
              <thead className="sticky top-0 bg-surface text-left text-xs text-ink-2">
                <tr>
                  <th className="py-1 font-medium">{interval === "hour" ? "Hour" : "Day"}</th>
                  <th className="py-1 text-right font-medium">Visitors</th>
                  <th className="py-1 text-right font-medium">Page views</th>
                  <th className="py-1 text-right font-medium">Sessions</th>
                </tr>
              </thead>
              <tbody>
                {points.map((p) => (
                  <tr key={p.bucket} className="border-t border-line">
                    <td className="py-1 text-ink-2">{formatBucketLong(p.bucket, interval)}</td>
                    <td className="py-1 text-right">{formatNumber(p.visitors)}</td>
                    <td className="py-1 text-right">{formatNumber(p.pageviews)}</td>
                    <td className="py-1 text-right">{formatNumber(p.sessions)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="h-72" role="img" aria-label={`${METRIC_LABEL[metric]} over time, ${totalLabel}`}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -8 }}>
                <defs>
                  <linearGradient id="trafficFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.22} />
                    <stop offset="100%" stopColor="var(--accent)" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} stroke="var(--grid)" />
                <XAxis
                  dataKey="bucket"
                  tickFormatter={(b: string) => formatBucketShort(b, interval)}
                  tick={{ fill: "var(--muted)", fontSize: 12 }}
                  axisLine={{ stroke: "var(--axis)" }}
                  tickLine={false}
                  minTickGap={24}
                />
                <YAxis
                  allowDecimals={false}
                  tickFormatter={(v: number) => formatNumber(v)}
                  tick={{ fill: "var(--muted)", fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                  width={48}
                />
                <Tooltip
                  content={(props) => <TooltipBox {...(props as TooltipContentProps<number, string>)} />}
                  cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
                />
                <Area
                  type="monotone"
                  dataKey={metric}
                  stroke="var(--accent)"
                  strokeWidth={2}
                  fill="url(#trafficFill)"
                  dot={false}
                  activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2, fill: "var(--accent)" }}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </section>
  );
}
