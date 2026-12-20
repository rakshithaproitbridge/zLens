import { useLocation, useNavigate } from "react-router-dom";

import type { Site } from "../api/types";

/** Switches between the user's websites while keeping the current date range. */
export function SiteSelector({ sites, currentId }: { sites: Site[]; currentId: string }) {
  const navigate = useNavigate();
  const { search } = useLocation();

  return (
    <label className="flex min-w-0 items-center gap-2">
      <span className="sr-only">Website</span>
      <select
        value={currentId}
        onChange={(e) => navigate(`/sites/${e.target.value}${search}`)}
        className="max-w-full min-w-0 truncate rounded-lg border border-line bg-surface py-2 pr-8 pl-3 text-sm font-medium text-ink focus:border-accent focus:outline-none sm:max-w-72"
      >
        {sites.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name}
            {s.is_demo && !/simulated/i.test(s.name) ? " (simulated)" : ""} — {s.domain}
          </option>
        ))}
      </select>
    </label>
  );
}
