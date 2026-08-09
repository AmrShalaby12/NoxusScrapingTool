"use client";
import { Activity, Building2, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { ErrorState, LoadingRows } from "@/components/page-parts";
import { api } from "@/lib/api";

type Overview = {
  users: number;
  organizations: number;
  runs: number;
  failed_runs: number;
};
export default function AdminPage() {
  const query = useQuery({
    queryKey: ["admin-overview"],
    queryFn: () => api<Overview>("/admin/overview"),
  });
  return (
    <AppShell title="Admin console">
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error ? (
        <ErrorState message={(query.error as Error).message} />
      ) : (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {([
          { label: "Users", value: query.data?.users ?? 0, Icon: Users },
          { label: "Organizations", value: query.data?.organizations ?? 0, Icon: Building2 },
          { label: "Runs", value: query.data?.runs ?? 0, Icon: Activity },
          { label: "Failed runs", value: query.data?.failed_runs ?? 0, Icon: Activity },
        ] as { label: string; value: number; Icon: LucideIcon }[]).map(({ label, value, Icon: Symbol }) => {
          return (
            <div className="surface p-5" key={String(label)}>
              <Symbol size={18} className="text-blue-700" />
              <p className="mt-6 text-2xl font-semibold">{value}</p>
                <p className="mt-1 text-sm text-slate-600">{label}</p>
              </div>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
