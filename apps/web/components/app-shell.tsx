"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  Blocks,
  Bot,
  Database,
  KeyRound,
  LayoutDashboard,
  Menu,
  RefreshCw,
  Search,
  Settings,
  Store,
  Users,
  Webhook,
  X,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, session, setSession } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

const links = [
  ["Overview", "/dashboard", LayoutDashboard],
  ["Store", "/store", Store],
  ["Job & talent search", "/search", Search],
  ["Data refresh", "/refresh", RefreshCw],
  ["Actors", "/actors", Blocks],
  ["Runs", "/runs", Bot],
  ["Datasets", "/datasets", Database],
  ["Schedules", "/schedules", BarChart3],
  ["Webhooks", "/webhooks", Webhook],
  ["API keys", "/api-keys", KeyRound],
  ["Team", "/team", Users],
  ["Usage & billing", "/usage", BarChart3],
  ["Settings", "/settings", Settings],
] as const;

type Me = {
  user: { email: string; first_name: string; is_platform_admin: boolean };
  organizations: { id: string; name: string; role: string }[];
};

export function AppShell({
  children,
  title,
  actions,
}: {
  children: React.ReactNode;
  title: string;
  actions?: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/me"),
    enabled: Boolean(session()),
  });
  const current = session();
  function logout() {
    setSession(null);
    router.push("/login");
  }
  function selectOrganization(id: string) {
    if (current) {
      setSession({ ...current, organization: id });
      router.refresh();
    }
  }
  const navigation = (
    <nav className="space-y-1">
      {links.map(([label, href, Icon]) => (
        <Link
          onClick={() => setOpen(false)}
          className={cn(
            "focus-ring flex h-10 items-center gap-3 rounded-md px-3 text-sm",
            pathname.startsWith(href)
              ? "bg-blue-50 text-blue-700"
              : "text-slate-600 hover:bg-slate-100",
          )}
          href={href}
          key={href}
        >
          <Icon size={17} />
          {label}
        </Link>
      ))}
      {me.data?.user.is_platform_admin && (
        <Link
          className="focus-ring flex h-10 items-center gap-3 rounded-md px-3 text-sm text-slate-600 hover:bg-slate-100"
          href="/admin"
        >
          <Settings size={17} />
          Admin console
        </Link>
      )}
    </nav>
  );
  return (
    <div className="min-h-screen bg-canvas lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="hidden border-r border-line bg-white px-4 py-5 lg:block">
        <Link
          href="/dashboard"
          className="mb-8 flex items-center gap-2 px-2 font-semibold tracking-wide text-ink"
        >
          <span className="grid h-7 w-7 place-items-center rounded bg-ink text-xs text-white">
            N
          </span>
          Noxus <span className="font-normal text-slate-400">Cloud</span>
        </Link>
        {navigation}
        <div className="mt-8 border-t border-line pt-4">
          <p className="px-3 text-xs font-medium uppercase text-slate-400">
            Workspace
          </p>
          <select
            aria-label="Workspace"
            className="mt-2 w-full rounded-md border border-line bg-white px-2 py-2 text-sm"
            value={current?.organization || ""}
            onChange={(event) => selectOrganization(event.target.value)}
          >
            {me.data?.organizations.map((organization) => (
              <option value={organization.id} key={organization.id}>
                {organization.name}
              </option>
            ))}
          </select>
        </div>
      </aside>
      {open && (
        <div
          className="fixed inset-0 z-20 bg-black/30 lg:hidden"
          onClick={() => setOpen(false)}
        >
          <aside
            className="h-full w-72 bg-white px-4 py-5"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="mb-7 flex items-center justify-between">
              <span className="font-semibold">Noxus Cloud</span>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setOpen(false)}
                aria-label="Close navigation"
              >
                <X size={18} />
              </Button>
            </div>
            {navigation}
          </aside>
        </div>
      )}
      <main className="min-w-0">
        <header className="flex h-16 items-center justify-between border-b border-line bg-white px-4 lg:px-8">
          <div className="flex items-center gap-3">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={19} />
            </Button>
            <h1 className="text-base font-semibold">{title}</h1>
          </div>
          <div className="flex items-center gap-3">
            {actions}
            <span className="hidden text-sm text-slate-500 sm:inline">
              {me.data?.user.email}
            </span>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Sign out"
              title="Sign out"
              onClick={logout}
            >
              <X size={17} />
            </Button>
          </div>
        </header>
        <div className="mx-auto max-w-[1500px] p-4 lg:p-8">{children}</div>
      </main>
    </div>
  );
}
