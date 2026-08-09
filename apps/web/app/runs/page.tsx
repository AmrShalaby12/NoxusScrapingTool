"use client";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { Run, RunTable } from "@/components/run-table";
import { api } from "@/lib/api";

export default function RunsPage() {
  const query = useQuery({
    queryKey: ["runs"],
    queryFn: () => api<Run[]>("/runs"),
  });
  return (
    <AppShell title="Runs">
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error ? (
        <ErrorState message={(query.error as Error).message} />
      ) : query.data?.length ? (
        <RunTable runs={query.data} />
      ) : (
        <EmptyState
          title="No runs yet"
          body="New runs appear here when an Actor is started."
        />
      )}
    </AppShell>
  );
}
