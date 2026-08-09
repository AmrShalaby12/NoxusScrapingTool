"use client";
import { Download, Search } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { api, download } from "@/lib/api";
import { formatDate } from "@/lib/utils";

type Dataset = {
  id: string;
  name: string;
  item_count: number;
  size_bytes: number;
  created_at: string;
};
type Item = { id: string; item_index: number; data: unknown };
export default function DatasetsPage() {
  const [selected, setSelected] = useState("");
  const [term, setTerm] = useState("");
  const list = useQuery({
    queryKey: ["datasets"],
    queryFn: () => api<Dataset[]>("/datasets"),
  });
  const items = useQuery({
    queryKey: ["dataset-items", selected],
    queryFn: () => api<Item[]>(`/datasets/${selected}/items`),
    enabled: Boolean(selected),
  });
  const datasets = (list.data || []).filter((item) =>
    item.name.toLowerCase().includes(term.toLowerCase()),
  );
  return (
    <AppShell title="Datasets">
      {list.isLoading ? (
        <LoadingRows />
      ) : list.error ? (
        <ErrorState message={(list.error as Error).message} />
      ) : !datasets.length ? (
        <EmptyState
          title="No datasets yet"
          body="Successful actor runs produce datasets here."
        />
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_420px]">
          <section>
            <div className="mb-4 flex max-w-sm items-center gap-2 rounded-md border border-line bg-white px-3">
              <Search size={16} className="text-slate-400" />
              <input
                className="h-9 w-full outline-none"
                value={term}
                onChange={(event) => setTerm(event.target.value)}
                placeholder="Search datasets"
              />
            </div>
            <div className="surface overflow-x-auto">
              <table className="w-full min-w-[600px] text-left text-sm">
                <thead className="border-b border-line bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Name</th>
                    <th className="px-4 py-3">Records</th>
                    <th className="px-4 py-3">Created</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((dataset) => (
                    <tr
                      key={dataset.id}
                      className="border-b border-line last:border-0"
                    >
                      <td className="px-4 py-3 font-medium">{dataset.name}</td>
                      <td className="px-4 py-3">
                        {dataset.item_count.toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-slate-600">
                        {formatDate(dataset.created_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          variant="ghost"
                          size="icon"
                          title="Preview dataset"
                          aria-label="Preview dataset"
                          onClick={() => setSelected(dataset.id)}
                        >
                          <Search size={16} />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <aside className="surface min-h-80 p-5">
            <h2 className="font-semibold">
              {selected ? "Preview" : "Select a dataset"}
            </h2>
            {selected && (
              <>
                <div className="mt-4 flex flex-wrap gap-2">
                  {["json", "csv", "xlsx"].map((format) => (
                    <Button
                      key={format}
                      variant="secondary"
                      onClick={() =>
                        download(
                          `/datasets/${selected}/export?format=${format}`,
                          `dataset.${format}`,
                        )
                      }
                    >
                      <Download size={14} />
                      {format.toUpperCase()}
                    </Button>
                  ))}
                </div>
                <pre className="mt-4 max-h-96 overflow-auto rounded-md bg-midnight p-4 text-xs text-slate-200">
                  {items.isLoading
                    ? "Loading records..."
                    : JSON.stringify(
                        items.data?.slice(0, 10).map((item) => item.data),
                        null,
                        2,
                      )}
                </pre>
              </>
            )}
          </aside>
        </div>
      )}
    </AppShell>
  );
}
