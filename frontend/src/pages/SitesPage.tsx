import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { useCreateDemoSite, useCreateSite, useSites } from "../api/hooks";
import type { Site } from "../api/types";
import { Layout } from "../components/Layout";
import { Snippet } from "../components/Snippet";
import { Button, Card, DemoBadge, ErrorBox, Field, Skeleton } from "../components/ui";
import { relativeTime } from "../lib/format";

function InstallStatus({ site }: { site: Site }) {
  if (site.is_demo) return <span className="text-xs text-ink-2">Generated sample traffic</span>;
  if (!site.last_event_at)
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-ink-2">
        <span className="h-2 w-2 rounded-full bg-axis" aria-hidden="true" /> Waiting for first event
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-2">
      <span className="h-2 w-2 rounded-full bg-good" aria-hidden="true" /> Receiving data · last activity{" "}
      {relativeTime(site.last_event_at)}
    </span>
  );
}

function AddSiteForm({ onCreated }: { onCreated: (site: Site) => void }) {
  const create = useCreateSite();
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate(
      { name, domain },
      {
        onSuccess: (site) => {
          setName("");
          setDomain("");
          onCreated(site);
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
      <Field label="Website name" placeholder="My Shop" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
      <Field label="Domain" placeholder="shop.example.com" required maxLength={255} value={domain} onChange={(e) => setDomain(e.target.value)} />
      <Button type="submit" disabled={create.isPending}>
        {create.isPending ? "Adding…" : "Add website"}
      </Button>
      {create.error ? (
        <div className="sm:col-span-3">
          <ErrorBox error={create.error} />
        </div>
      ) : null}
    </form>
  );
}

export function SitesPage() {
  const sites = useSites();
  const demo = useCreateDemoSite();
  const [justCreated, setJustCreated] = useState<Site | null>(null);
  const hasDemo = sites.data?.some((s) => s.is_demo);

  return (
    <Layout>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Your websites</h1>
          <p className="text-sm text-ink-2">Add a website, paste its snippet, and its visitors appear here.</p>
        </div>
      </div>

      <Card title="Add a website" className="mb-6">
        <AddSiteForm onCreated={setJustCreated} />
        {justCreated && (
          <div className="mt-4 rounded-lg border border-accent/40 bg-accent-tint/40 p-4">
            <p className="mb-2 text-sm font-medium text-ink">
              {justCreated.name} added. Install this snippet on your website:
            </p>
            <Snippet code={justCreated.snippet} />
            <Link to={`/sites/${justCreated.id}`} className="mt-3 inline-block text-sm font-medium text-accent hover:underline">
              Open its dashboard →
            </Link>
          </div>
        )}
      </Card>

      {sites.error ? (
        <ErrorBox error={sites.error} onRetry={() => sites.refetch()} />
      ) : sites.isPending ? (
        <div className="grid gap-3 md:grid-cols-2">
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
        </div>
      ) : sites.data.length === 0 ? (
        <Card>
          <p className="text-sm text-ink-2">You haven't added any websites yet. Add one above, or explore a demo first.</p>
        </Card>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {sites.data.map((site) => (
            <li key={site.id} className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                    <span className="truncate">{site.name}</span>
                    {site.is_demo && <DemoBadge />}
                  </h2>
                  <p className="truncate text-sm text-ink-2">{site.domain}</p>
                </div>
              </div>
              <InstallStatus site={site} />
              <div className="mt-auto flex flex-wrap gap-2">
                <Link to={`/sites/${site.id}`} className="rounded-lg bg-accent px-3.5 py-2 text-sm font-medium text-white hover:bg-accent-strong">
                  View dashboard
                </Link>
                <Link
                  to={`/sites/${site.id}/settings`}
                  className="rounded-lg border border-line px-3.5 py-2 text-sm font-medium text-ink hover:bg-surface-2"
                >
                  Settings & snippet
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}

      <Card title="Demo data" className="mt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-xl text-sm text-ink-2">
            {hasDemo
              ? "Regenerate the demo site with a fresh 30 days of simulated traffic. Only the demo site is affected; your real websites and their data are never touched."
              : "Create a separate “Demo (simulated data)” website with 30 days of generated traffic to explore every chart. It is clearly labelled and never mixed with real data."}
          </p>
          <Button variant="secondary" onClick={() => demo.mutate()} disabled={demo.isPending}>
            {demo.isPending ? "Generating…" : hasDemo ? "Regenerate demo data" : "Create demo site"}
          </Button>
        </div>
        {demo.error ? (
          <div className="mt-3">
            <ErrorBox error={demo.error} />
          </div>
        ) : null}
      </Card>
    </Layout>
  );
}
