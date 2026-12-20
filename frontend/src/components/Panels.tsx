import { useState, type ReactNode } from "react";

import { useBreakdown, useCustomEvents, useFunnel, usePages, useScroll } from "../api/hooks";
import type { BreakdownRow, Dimension } from "../api/types";
import type { DateRange } from "../lib/dateRange";
import { countryFlag, countryName, deviceLabel, formatDuration, formatNumber, formatPct, sourceLabel } from "../lib/format";
import { BarList, type BarListRow } from "./BarList";
import { EmptyState, ErrorBox, Skeleton, cx } from "./ui";

// ----------------------------------------------------------------------------- shell

function Panel<T extends string>({
  title,
  tabs,
  active,
  onTab,
  children,
  dimmed,
}: {
  title: string;
  tabs?: { id: T; label: string }[];
  active?: T;
  onTab?: (id: T) => void;
  children: ReactNode;
  dimmed?: boolean;
}) {
  return (
    <section className="flex flex-col rounded-xl border border-line bg-surface">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {tabs && (
          <div role="tablist" aria-label={title} className="flex gap-1">
            {tabs.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={active === t.id}
                onClick={() => onTab?.(t.id)}
                className={cx(
                  "rounded-md px-2 py-1 text-xs font-medium",
                  active === t.id ? "bg-surface-2 text-ink" : "text-ink-2 hover:text-ink",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
        )}
      </header>
      <div className={cx("flex-1 p-4 transition-opacity", dimmed && "opacity-60")}>{children}</div>
    </section>
  );
}

function Loading() {
  return (
    <div className="space-y-2" aria-hidden="true">
      {[80, 60, 45, 30].map((w) => (
        <Skeleton key={w} className="h-8" />
      ))}
    </div>
  );
}

interface QueryLike<T> {
  data?: T;
  error: unknown;
  isPending: boolean;
  isPlaceholderData: boolean;
  refetch: () => unknown;
}

function render<T>(q: QueryLike<T>, isEmpty: (d: T) => boolean, view: (d: T) => ReactNode, emptyText: string) {
  if (q.error && !q.data) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (q.isPending || !q.data) return <Loading />;
  if (isEmpty(q.data)) return <EmptyState title={emptyText} />;
  return view(q.data);
}

// ----------------------------------------------------------------------------- breakdowns

const LABELERS: Partial<Record<Dimension, (v: string | null) => ReactNode>> = {
  source: (v) => sourceLabel(v),
  device: (v) => deviceLabel(v),
  country: (v) => (
    <>
      <span aria-hidden="true">{countryFlag(v)}</span> {countryName(v)}
    </>
  ),
};

function breakdownRows(rows: BreakdownRow[], dimension: Dimension): BarListRow[] {
  const label = LABELERS[dimension] ?? ((v: string | null) => v ?? "Unknown");
  return rows.map((r) => ({
    key: r.value ?? "__unknown__",
    label: label(r.value),
    title: r.value ?? "Unknown",
    value: r.sessions,
    display: formatNumber(r.sessions),
    extra: [formatPct(r.pct, 0), formatPct(r.bounce_rate, 0)],
  }));
}

function BreakdownPanel({
  siteId,
  range,
  title,
  tabs,
  labelHeader,
}: {
  siteId: string;
  range: DateRange;
  title: string;
  tabs: { id: Dimension; label: string; empty: string }[];
  labelHeader: (d: Dimension) => string;
}) {
  const [dimension, setDimension] = useState<Dimension>(tabs[0].id);
  const q = useBreakdown(siteId, range, dimension);
  const tab = tabs.find((t) => t.id === dimension)!;
  return (
    <Panel
      title={title}
      tabs={tabs.length > 1 ? tabs : undefined}
      active={dimension}
      onTab={setDimension}
      dimmed={q.isPlaceholderData}
    >
      {render(
        q,
        (d) => d.rows.length === 0,
        (d) => (
          <BarList
            rows={breakdownRows(d.rows, dimension)}
            labelHeader={labelHeader(dimension)}
            valueHeader="Sessions"
            extraHeaders={["Share", "Bounce"]}
          />
        ),
        tab.empty,
      )}
    </Panel>
  );
}

export function SourcesPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  return (
    <BreakdownPanel
      siteId={siteId}
      range={range}
      title="Traffic sources"
      tabs={[
        { id: "source", label: "Channels", empty: "No visits in this period" },
        { id: "referrer", label: "Referrers", empty: "No referring websites in this period" },
        { id: "utm_campaign", label: "Campaigns", empty: "No UTM campaigns in this period" },
      ]}
      labelHeader={(d) => (d === "source" ? "Channel" : d === "referrer" ? "Website" : "Campaign")}
    />
  );
}

export function DevicesPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  return (
    <BreakdownPanel
      siteId={siteId}
      range={range}
      title="Devices"
      tabs={[
        { id: "device", label: "Type", empty: "No visits in this period" },
        { id: "browser", label: "Browser", empty: "No visits in this period" },
        { id: "os", label: "OS", empty: "No visits in this period" },
      ]}
      labelHeader={(d) => (d === "device" ? "Device" : d === "browser" ? "Browser" : "Operating system")}
    />
  );
}

export function CountriesPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  return (
    <BreakdownPanel
      siteId={siteId}
      range={range}
      title="Countries"
      tabs={[{ id: "country", label: "Countries", empty: "No visits in this period" }]}
      labelHeader={() => "Country"}
    />
  );
}

// ----------------------------------------------------------------------------- pages

export function PagesPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  const [tab, setTab] = useState<"top" | "entry">("top");
  const pages = usePages(siteId, range);
  const entries = useBreakdown(siteId, range, "entry_page", 20);
  const active = tab === "top" ? pages : entries;

  return (
    <Panel
      title="Pages"
      tabs={[
        { id: "top", label: "Top pages" },
        { id: "entry", label: "Entry pages" },
      ]}
      active={tab}
      onTab={setTab}
      dimmed={active.isPlaceholderData}
    >
      {tab === "top"
        ? render(
            pages,
            (d) => d.rows.length === 0,
            (d) => (
              <BarList
                labelHeader="Page"
                valueHeader="Views"
                extraHeaders={["Visitors", "Avg. time", "Scroll"]}
                rows={d.rows.map((r) => ({
                  key: r.path,
                  label: <span className="truncate font-mono text-xs">{r.path}</span>,
                  title: r.path,
                  value: r.pageviews,
                  display: formatNumber(r.pageviews),
                  extra: [formatNumber(r.visitors), formatDuration(r.avg_time_s), formatPct(r.avg_scroll_pct, 0)],
                }))}
              />
            ),
            "No page views in this period",
          )
        : render(
            entries,
            (d) => d.rows.length === 0,
            (d) => (
              <BarList
                labelHeader="Landing page"
                valueHeader="Sessions"
                extraHeaders={["Share", "Bounce"]}
                rows={d.rows.map((r) => ({
                  key: r.value ?? "__unknown__",
                  label: <span className="truncate font-mono text-xs">{r.value ?? "Unknown"}</span>,
                  title: r.value ?? "Unknown",
                  value: r.sessions,
                  display: formatNumber(r.sessions),
                  extra: [formatPct(r.pct, 0), formatPct(r.bounce_rate, 0)],
                }))}
              />
            ),
            "No sessions in this period",
          )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- events & scroll

export function EventsPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  const q = useCustomEvents(siteId, range);
  return (
    <Panel title="Custom events" dimmed={q.isPlaceholderData}>
      {render(
        q,
        (d) => d.rows.length === 0,
        (d) => (
          <BarList
            labelHeader="Event"
            valueHeader="Count"
            extraHeaders={["Visitors"]}
            rows={d.rows.map((r) => ({
              key: r.name,
              label: <span className="truncate font-mono text-xs">{r.name}</span>,
              title: r.name,
              value: r.count,
              display: formatNumber(r.count),
              extra: [formatNumber(r.visitors)],
            }))}
          />
        ),
        "No custom events yet",
      )}
      <p className="mt-3 text-xs text-ink-2">
        Track clicks with <code className="rounded bg-surface-2 px-1">data-zlens-event="name"</code> or{" "}
        <code className="rounded bg-surface-2 px-1">zlens.track("name")</code>.
      </p>
    </Panel>
  );
}

export function ScrollPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  const q = useScroll(siteId, range);
  return (
    <Panel title="Scroll depth" dimmed={q.isPlaceholderData}>
      {render(
        q,
        (d) => d.pageviews_measured === 0,
        (d) => (
          <>
            <p className="mb-3 text-sm text-ink-2">
              Average depth <span className="font-semibold text-ink">{formatPct(d.avg_depth_pct, 0)}</span> across{" "}
              {formatNumber(d.pageviews_measured)} page views
            </p>
            <BarList
              labelHeader="Reached"
              valueHeader="Share"
              extraHeaders={["Page views"]}
              rows={d.reached.map((r) => ({
                key: String(r.depth),
                label: `${r.depth}% of page`,
                value: r.pct ?? 0,
                display: formatPct(r.pct, 0),
                extra: [formatNumber(r.pageviews)],
              }))}
            />
          </>
        ),
        "No scroll data in this period",
      )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- funnel

const DEFAULT_FUNNEL_STEPS = ["add_to_cart", "checkout_click"];

/**
 * Sessions that visited the site, then did each event step IN ORDER within the same
 * session. Bars are relative to the first step, so the shape shows where visitors drop off.
 */
export function FunnelPanel({ siteId, range }: { siteId: string; range: DateRange }) {
  const q = useFunnel(siteId, range, DEFAULT_FUNNEL_STEPS);
  return (
    <Panel title="Conversion funnel" dimmed={q.isPlaceholderData}>
      {render(
        q,
        (d) => d.total_sessions === 0,
        (d) =>
          d.steps[1].sessions === 0 ? (
            <EmptyState title="Not enough event data for this funnel yet">
              No session in this period recorded <code className="rounded bg-surface-2 px-1">{d.steps[1].label}</code>.
              Tag the button with <code className="rounded bg-surface-2 px-1">data-zlens-event="{d.steps[1].label}"</code>.
            </EmptyState>
          ) : (
            <>
              <BarList
                labelHeader="Step"
                valueHeader="Sessions"
                extraHeaders={["From previous", "Drop-off"]}
                rows={d.steps.map((s, i) => ({
                  key: s.name,
                  label: (
                    <span className="truncate">
                      <span className="text-ink-2">{i + 1}.</span>{" "}
                      {s.name === "visit" ? s.label : <span className="font-mono text-xs">{s.label}</span>}
                    </span>
                  ),
                  title: s.label,
                  value: s.sessions,
                  display: formatNumber(s.sessions),
                  extra: [
                    i === 0 ? "—" : formatPct(s.conversion_from_previous_pct),
                    i === 0 ? "—" : `${formatNumber(s.dropoff_sessions)} (${formatPct(s.dropoff_pct, 0)})`,
                  ],
                }))}
              />
              <p className="mt-3 text-sm text-ink-2">
                Overall conversion{" "}
                <span className="font-semibold text-ink">{formatPct(d.overall_conversion_pct)}</span>:{" "}
                {formatNumber(d.completed_sessions)} of {formatNumber(d.total_sessions)} sessions reached{" "}
                <code className="rounded bg-surface-2 px-1">{d.steps[d.steps.length - 1].label}</code>.
              </p>
            </>
          ),
        "No visits in this period",
      )}
      <p className="mt-3 text-xs text-ink-2">
        Counts unique sessions that did each step in order, within the same visit.{" "}
        <code className="rounded bg-surface-2 px-1">checkout_click</code> is a click on the checkout button, not a
        completed purchase.
      </p>
    </Panel>
  );
}
