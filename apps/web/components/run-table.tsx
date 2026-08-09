import Link from "next/link";
import { StatusBadge } from "@/components/page-parts";
import { formatDate } from "@/lib/utils";

export type Run = {
  id: string;
  actor_name: string;
  actor_slug: string;
  status: string;
  created_at: string;
  duration_ms: number;
  dataset_id?: string;
};

export function RunTable({ runs }: { runs: Run[] }) {
  return (
    <div className="surface overflow-x-auto">
      <table className="w-full min-w-[650px] text-left text-sm">
        <thead className="border-b border-line bg-slate-50 text-xs uppercase text-slate-500">
          <tr>
            <th className="px-4 py-3 font-medium">Actor</th>
            <th className="px-4 py-3 font-medium">Status</th>
            <th className="px-4 py-3 font-medium">Started</th>
            <th className="px-4 py-3 font-medium">Duration</th>
            <th className="px-4 py-3" />
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr className="border-b border-line last:border-0" key={run.id}>
              <td className="px-4 py-3">
                <div className="font-medium">{run.actor_name}</div>
                <div className="text-xs text-slate-500">{run.actor_slug}</div>
              </td>
              <td className="px-4 py-3">
                <StatusBadge value={run.status} />
              </td>
              <td className="px-4 py-3 text-slate-600">
                {formatDate(run.created_at)}
              </td>
              <td className="px-4 py-3 text-slate-600">
                {run.duration_ms
                  ? `${(run.duration_ms / 1000).toFixed(1)}s`
                  : "-"}
              </td>
              <td className="px-4 py-3 text-right">
                <Link
                  href={`/runs/${run.id}`}
                  className="text-blue-700 hover:underline"
                >
                  View
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
