"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { RefreshCw, Square } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows, StatusBadge } from "@/components/page-parts";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";

type RunDetail = {
  id: string;
  actor_name: string;
  actor_slug: string;
  status: string;
  input: Record<string, unknown>;
  duration_ms: number;
  created_at: string;
  started_at?: string;
  finished_at?: string;
  error_message: string;
  dataset_id?: string;
  logs: {
    id: string;
    level: string;
    message: string;
    sequence: number;
    created_at: string;
  }[];
};
export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["run", id],
    queryFn: () => api<RunDetail>(`/runs/${id}`),
    refetchInterval: (data) =>
      data?.state.data?.status === "running" ||
      data?.state.data?.status === "queued"
        ? 2000
        : false,
  });
  const run = query.data;
  async function action(path: string) {
    await api(path, { method: "POST" });
    client.invalidateQueries({ queryKey: ["run", id] });
  }
  return (
    <AppShell
      title={run ? run.actor_name : "Run"}
      actions={
        run && ["queued", "running"].includes(run.status) ? (
          <Button variant="danger" onClick={() => action(`/runs/${id}/abort`)}>
            <Square size={15} />
            Cancel
          </Button>
        ) : undefined
      }
    >
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error || !run ? (
        <ErrorState
          message={(query.error as Error).message || "Run not found"}
        />
      ) : (
        <>
          <div className="surface flex flex-wrap items-center justify-between gap-4 p-5">
            <div>
              <div className="flex items-center gap-3">
                <StatusBadge value={run.status} />
                <span className="text-sm text-slate-500">{run.actor_slug}</span>
              </div>
              <p className="mt-3 text-sm text-slate-600">
                Started {formatDate(run.started_at || run.created_at)}
                {run.duration_ms
                  ? `, ran ${(run.duration_ms / 1000).toFixed(1)} seconds`
                  : ""}
              </p>
            </div>
            {["failed", "aborted", "timed_out"].includes(run.status) && (
              <Button
                variant="secondary"
                onClick={() => action(`/runs/${id}/retry`)}
              >
                <RefreshCw size={15} />
                Retry
              </Button>
            )}
          </div>
          <div className="mt-6 grid gap-6 xl:grid-cols-2">
            <section>
              <h2 className="mb-3 font-semibold">Live logs</h2>
              <div className="min-h-80 overflow-auto rounded-md bg-midnight p-4 font-mono text-xs leading-6 text-slate-200">
                {run.logs.length ? (
                  run.logs.map((log) => (
                    <p key={log.id || log.sequence}>
                      <span className="text-blue-300">[{log.level}]</span>{" "}
                      {log.message}
                    </p>
                  ))
                ) : (
                  <p className="text-slate-400">
                    Waiting for the first log event...
                  </p>
                )}
              </div>
            </section>
            <section className="space-y-6">
              <div>
                <h2 className="mb-3 font-semibold">Input</h2>
                <pre className="overflow-auto rounded-md border border-line bg-white p-4 text-xs">
                  {JSON.stringify(run.input, null, 2)}
                </pre>
              </div>
              {run.error_message && (
                <div>
                  <h2 className="mb-3 font-semibold">Error</h2>
                  <p className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                    {run.error_message}
                  </p>
                </div>
              )}
              {run.dataset_id && (
                <div className="surface p-5">
                  <h2 className="font-semibold">Output dataset</h2>
                  <p className="mt-1 text-sm text-slate-600">
                    Run output is ready for preview and export.
                  </p>
                  <Link
                    className="mt-4 inline-block text-sm text-blue-700"
                    href={`/datasets?dataset=${run.dataset_id}`}
                  >
                    Open dataset
                  </Link>
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </AppShell>
  );
}
