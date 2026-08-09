"use client";
import { Copy, Plus, Trash2 } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";

type Key = {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  last_used_at?: string;
  expires_at?: string;
  active: boolean;
  raw_key?: string;
};
export default function APIKeysPage() {
  const client = useQueryClient();
  const [show, setShow] = useState(false);
  const [raw, setRaw] = useState("");
  const [error, setError] = useState("");
  const keys = useQuery({
    queryKey: ["keys"],
    queryFn: () => api<Key[]>("/api-keys"),
  });
  async function create(form: FormData) {
    setError("");
    try {
      const key = await api<Key>("/api-keys", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          scopes: String(form.get("scopes"))
            .split(",")
            .map((value) => value.trim()),
        }),
      });
      setRaw(key.raw_key || "");
      setShow(false);
      client.invalidateQueries({ queryKey: ["keys"] });
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not create API key",
      );
    }
  }
  return (
    <AppShell
      title="API keys"
      actions={
        <Button onClick={() => setShow(!show)}>
          <Plus size={16} />
          Create key
        </Button>
      }
    >
      {raw && (
        <div className="mb-6 rounded-md border border-blue-200 bg-blue-50 p-4 text-sm text-blue-900">
          <p className="font-medium">
            Copy this key now. It will not be shown again.
          </p>
          <div className="mt-2 flex gap-2">
            <code className="min-w-0 flex-1 overflow-x-auto rounded bg-white p-2">
              {raw}
            </code>
            <Button
              variant="secondary"
              size="icon"
              title="Copy key"
              aria-label="Copy key"
              onClick={() => navigator.clipboard.writeText(raw)}
            >
              <Copy size={16} />
            </Button>
          </div>
        </div>
      )}
      {show && (
        <form
          action={create}
          className="surface mb-6 grid gap-4 p-5 md:grid-cols-2"
        >
          <label className="text-sm font-medium">
            Name
            <input
              name="name"
              className="mt-1 w-full rounded-md border border-line p-2"
              required
            />
          </label>
          <label className="text-sm font-medium">
            Scopes
            <input
              name="scopes"
              className="mt-1 w-full rounded-md border border-line p-2"
              defaultValue="runs:read,runs:write"
              required
            />
          </label>
          {error && (
            <p className="text-sm text-red-700 md:col-span-2">{error}</p>
          )}
          <div className="md:col-span-2">
            <Button type="submit">Create API key</Button>
          </div>
        </form>
      )}
      {keys.isLoading ? (
        <LoadingRows />
      ) : keys.error ? (
        <ErrorState message={(keys.error as Error).message} />
      ) : keys.data?.length ? (
        <div className="surface overflow-x-auto">
          <table className="w-full min-w-[650px] text-sm">
            <thead className="border-b border-line bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Prefix</th>
                <th className="px-4 py-3">Scopes</th>
                <th className="px-4 py-3">Last used</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {keys.data.map((key) => (
                <tr className="border-b border-line last:border-0" key={key.id}>
                  <td className="px-4 py-3 font-medium">{key.name}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {key.prefix}...
                  </td>
                  <td className="px-4 py-3 text-slate-600">
                    {key.scopes.join(", ")}
                  </td>
                  <td className="px-4 py-3">{formatDate(key.last_used_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <Button
                      variant="ghost"
                      size="icon"
                      title="Revoke API key"
                      aria-label="Revoke API key"
                      onClick={async () => {
                        if (window.confirm(`Revoke ${key.name}?`)) {
                          await api(`/api-keys/${key.id}`, {
                            method: "DELETE",
                          });
                          client.invalidateQueries({ queryKey: ["keys"] });
                        }
                      }}
                    >
                      <Trash2 size={16} />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState
          title="No API keys"
          body="Create a scoped API key for programmatic jobs."
        />
      )}
    </AppShell>
  );
}
