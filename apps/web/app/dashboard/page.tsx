"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { Run, RunTable } from "@/components/run-table";
import { api } from "@/lib/api";

type Dashboard = {
  runs: number;
  success_rate: number;
  dataset_records: number;
  compute_seconds: number;
  recent_runs: Run[];
};
export default function DashboardPage() {
  const query = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/dashboard"),
  });
  const data = query.data;
  return (
    <AppShell
      title="Overview"
      actions={
        <Link
          className="rounded-md bg-ink px-3 py-2 text-sm font-medium text-white"
          href="/actors"
        >
          New run
        </Link>
      }
    >
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error ? (
        <ErrorState message={(query.error as Error).message} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              ["Runs", data?.runs || 0],
              ["Success rate", `${data?.success_rate || 0}%`],
              [
                "Dataset records",
                (data?.dataset_records || 0).toLocaleString(),
              ],
              ["Compute usage", `${(data?.compute_seconds || 0).toFixed(0)}s`],
            ].map(([label, value]) => (
              <div key={String(label)} className="surface p-4">
                <p className="text-sm text-slate-500">{label}</p>
                <p className="mt-2 text-2xl font-semibold">{value}</p>
              </div>
            ))}
          </div>
          <section className="mt-8">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold">Recent runs</h2>
              <Link className="text-sm text-blue-700" href="/runs">
                All runs
              </Link>
            </div>
            {data?.recent_runs.length ? (
              <RunTable runs={data.recent_runs} />
            ) : (
              <EmptyState
                title="No runs yet"
                body="Browse approved Actors to launch your first compliant collection."
              />
            )}
          </section>
        </>
      )}
    </AppShell>
  );
}
