import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useLogout, useMe } from "../api/hooks";
import { Button, Logo } from "./ui";

/** App shell for logged-in pages: top bar with logo, optional controls, and account menu. */
export function Layout({ children, controls }: { children: ReactNode; controls?: ReactNode }) {
  const { data: me } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-line bg-surface/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <Link to="/sites" aria-label="zLens home">
            <Logo />
          </Link>
          <div className="order-3 flex w-full flex-wrap items-center gap-2 sm:order-none sm:w-auto sm:flex-1">
            {controls}
          </div>
          <div className="ml-auto flex items-center gap-2">
            <Link to="/sites" className="hidden rounded-lg px-2 py-1 text-sm text-ink-2 hover:text-ink sm:inline">
              Websites
            </Link>
            {me && (
              <span className="hidden max-w-48 truncate text-sm text-ink-2 md:inline" title={me.email}>
                {me.email}
              </span>
            )}
            <Button
              variant="ghost"
              onClick={() => logout.mutate(undefined, { onSettled: () => navigate("/login") })}
              disabled={logout.isPending}
            >
              Log out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </div>
  );
}
