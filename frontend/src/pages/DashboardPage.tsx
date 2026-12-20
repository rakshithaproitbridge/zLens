import { useMemo } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";

import { useSite, useSites, useSummary, useTimeseries } from "../api/hooks";
import { ApiError } from "../api/client";
import { DateRangePicker } from "../components/DateRangePicker";
import { KpiCards, type ChartMetric } from "../components/KpiCards";
import { Layout } from "../components/Layout";
import {
  CountriesPanel,
  DevicesPanel,
  EventsPanel,
  FunnelPanel,
  PagesPanel,
  ScrollPanel,
  SourcesPanel,
} from "../components/Panels";
import { SiteSelector } from "../components/SiteSelector";
import { Snippet } from "../components/Snippet";
import { TrafficChart } from "../components/TrafficChart";
import { Card, DemoBadge, ErrorBox, Skeleton, Spinner } from "../components/ui";
import { resolveRange } from "../lib/dateRange";
import { relativeTime } from "../lib/format";

const METRICS: ChartMetric[] = ["visitors", "pageviews", "sessions"];

export function DashboardPage() {
  const { siteId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const range = useMemo(() => resolveRange(params), [params]);
  const metric = (METRICS.includes(params.get("metric") as ChartMetric) ? params.get("metric") : "visitors") as ChartMetric;

  const sites = useSites();
  const site = useSite(siteId);
  const summary = useSummary(siteId, range);
  const series = useTimeseries(siteId, range);

  if (site.error instanceof ApiError && (site.error.status === 404 || site.error.status === 422)) {
    // Not one of this user's sites (or a malformed id): back to the list.
    return <Navigate to="/sites" replace />;
  }

  function setMetric(m: ChartMetric) {
    const next = new URLSearchParams(params);
    next.set("metric", m);
    setParams(next, { replace: true });
  }

  const controls = (
    <>
      {sites.data && <SiteSelector sites={sites.data} currentId={siteId} />}
      <DateRangePicker range={range} />
    </>
  );

  return (
    <Layout controls={controls}>
      {site.isPending ? (
        <Spinner />
      ) : site.error ? (
        <ErrorBox error={site.error} onRetry={() => site.refetch()} />
      ) : (
        <>
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold text-ink">
                <span className="truncate">{site.data.name}</span>
                {site.data.is_demo && <DemoBadge />}
              </h1>
              <p className="text-sm text-ink-2">
                {site.data.domain}
                {!site.data.is_demo && site.data.last_event_at && (
                  <> · last activity {relativeTime(site.data.last_event_at)}</>
                )}
                {" · "}times shown in {range.tz}
              </p>
            </div>
            <Link to={`/sites/${siteId}/settings`} className="text-sm font-medium text-accent hover:underline">
              Settings & snippet
            </Link>
          </div>

          {site.data.is_demo && (
            <p className="mb-4 rounded-lg bg-warn-bg px-3 py-2 text-sm text-warn-ink">
              This is a demo website filled with <strong>simulated</strong> traffic so you can explore every chart.
              It contains no real visitors and is kept completely separate from your real websites.
            </p>
          )}

          {!site.data.is_demo && !site.data.last_event_at && (
            <Card title="Waiting for the first visit" className="mb-5">
              <p className="mb-3 text-sm text-ink-2">
                Add this snippet to <strong>{site.data.domain}</strong>, then open the site in a browser. Data appears
                here within seconds.
              </p>
              <Snippet code={site.data.snippet} />
            </Card>
          )}

          <div className="space-y-5">
            {summary.error && !summary.data ? (
              <ErrorBox error={summary.error} onRetry={() => summary.refetch()} />
            ) : summary.data ? (
              <KpiCards summary={summary.data} metric={metric} onMetricChange={setMetric} dimmed={summary.isPlaceholderData} />
            ) : (
              <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
                {Array.from({ length: 5 }, (_, i) => (
                  <Skeleton key={i} className="h-24" />
                ))}
              </div>
            )}

            {series.error && !series.data ? (
              <ErrorBox error={series.error} onRetry={() => series.refetch()} />
            ) : series.data ? (
              <TrafficChart data={series.data} metric={metric} dimmed={series.isPlaceholderData} />
            ) : (
              <Skeleton className="h-80" />
            )}

            <div className="grid gap-5 lg:grid-cols-2">
              <SourcesPanel siteId={siteId} range={range} />
              <PagesPanel siteId={siteId} range={range} />
              <CountriesPanel siteId={siteId} range={range} />
              <DevicesPanel siteId={siteId} range={range} />
              <EventsPanel siteId={siteId} range={range} />
              <ScrollPanel siteId={siteId} range={range} />
              <div className="lg:col-span-2">
                <FunnelPanel siteId={siteId} range={range} />
              </div>
            </div>
          </div>
        </>
      )}
    </Layout>
  );
}
