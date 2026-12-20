import type { ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { useMe, useSites } from "./api/hooks";
import { ErrorBox, Logo, Spinner } from "./components/ui";
import { LoginPage, SignupPage } from "./pages/AuthPages";
import { DashboardPage } from "./pages/DashboardPage";
import { SiteSettingsPage } from "./pages/SiteSettingsPage";
import { SitesPage } from "./pages/SitesPage";

/** Pages behind login. The server still enforces auth on every API call;
 *  this only decides what to render. */
function RequireAuth({ children }: { children: ReactNode }) {
  const { data: me, isPending, error, refetch } = useMe();
  const location = useLocation();
  if (isPending)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  if (error)
    return (
      <div className="mx-auto max-w-md p-8">
        <ErrorBox error={error} onRetry={() => refetch()} />
      </div>
    );
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  return <>{children}</>;
}

/** "/" -> the first website's dashboard if there is one, otherwise the website list. */
function Home() {
  const sites = useSites();
  if (sites.isPending)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  const first = sites.data?.find((s) => !s.is_demo) ?? sites.data?.[0];
  return <Navigate to={first ? `/sites/${first.id}` : "/sites"} replace />;
}

function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 p-8 text-center">
      <Logo />
      <p className="text-ink-2">This page doesn't exist.</p>
      <Link to="/" className="font-medium text-accent hover:underline">
        Go to your dashboard
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/" element={<RequireAuth><Home /></RequireAuth>} />
      <Route path="/sites" element={<RequireAuth><SitesPage /></RequireAuth>} />
      <Route path="/sites/:siteId" element={<RequireAuth><DashboardPage /></RequireAuth>} />
      <Route path="/sites/:siteId/settings" element={<RequireAuth><SiteSettingsPage /></RequireAuth>} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
