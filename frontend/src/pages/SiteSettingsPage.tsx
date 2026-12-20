import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { useDeleteSite, useSite, useUpdateSite } from "../api/hooks";
import { Layout } from "../components/Layout";
import { Snippet } from "../components/Snippet";
import { Button, Card, DemoBadge, ErrorBox, Field, Spinner } from "../components/ui";
import { relativeTime } from "../lib/format";

export function SiteSettingsPage() {
  const { siteId = "" } = useParams();
  const site = useSite(siteId);
  const update = useUpdateSite(siteId);
  const remove = useDeleteSite(siteId);
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [confirm, setConfirm] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (site.data) {
      setName(site.data.name);
      setDomain(site.data.domain);
    }
  }, [site.data]);

  if (site.error instanceof ApiError && (site.error.status === 404 || site.error.status === 422)) {
    return <Navigate to="/sites" replace />;
  }

  function save(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    update.mutate({ name, domain }, { onSuccess: () => setSaved(true) });
  }

  return (
    <Layout>
      {site.isPending ? (
        <Spinner />
      ) : site.error ? (
        <ErrorBox error={site.error} onRetry={() => site.refetch()} />
      ) : (
        <div className="mx-auto max-w-3xl space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h1 className="flex items-center gap-2 text-2xl font-semibold text-ink">
              {site.data.name} {site.data.is_demo && <DemoBadge />}
            </h1>
            <Link to={`/sites/${siteId}`} className="text-sm font-medium text-accent hover:underline">
              ← Back to dashboard
            </Link>
          </div>

          <Card title="Tracking snippet">
            {site.data.is_demo ? (
              <p className="text-sm text-ink-2">
                The demo site holds simulated data only and does not accept live tracking events.
              </p>
            ) : (
              <>
                <p className="mb-3 text-sm text-ink-2">
                  Tracking ID <code className="rounded bg-surface-2 px-1">{site.data.tracking_id}</code> ·{" "}
                  {site.data.last_event_at
                    ? `receiving data, last activity ${relativeTime(site.data.last_event_at)}`
                    : "waiting for the first event"}
                </p>
                <Snippet code={site.data.snippet} />
                <p className="mt-3 text-xs text-ink-2">
                  The tracking ID is public by design (it is visible in your page source). It identifies the website;
                  it does not grant access to your analytics.
                </p>
              </>
            )}
          </Card>

          <Card title="Website details">
            <form onSubmit={save} className="space-y-4">
              <Field label="Name" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
              <Field
                label="Domain"
                required
                maxLength={255}
                value={domain}
                hint="Changing the domain keeps all existing analytics history."
                onChange={(e) => setDomain(e.target.value)}
              />
              {update.error ? <ErrorBox error={update.error} /> : null}
              <div className="flex items-center gap-3">
                <Button type="submit" disabled={update.isPending}>
                  {update.isPending ? "Saving…" : "Save changes"}
                </Button>
                {saved && <span className="text-sm text-good">Saved ✓</span>}
              </div>
            </form>
          </Card>

          <Card title={<span className="text-bad">Delete website</span>}>
            <p className="mb-3 text-sm text-ink-2">
              This permanently deletes <strong>{site.data.name}</strong> and all of its analytics data. Type the
              website name to confirm.
            </p>
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-56 flex-1">
                <Field label="Website name" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
              </div>
              <Button
                variant="danger"
                disabled={confirm !== site.data.name || remove.isPending}
                onClick={() => remove.mutate(undefined, { onSuccess: () => navigate("/sites", { replace: true }) })}
              >
                {remove.isPending ? "Deleting…" : "Delete website"}
              </Button>
            </div>
            {remove.error ? (
              <div className="mt-3">
                <ErrorBox error={remove.error} />
              </div>
            ) : null}
          </Card>
        </div>
      )}
    </Layout>
  );
}
