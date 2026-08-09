"use client";
import { Plus, Send } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { api } from "@/lib/api";

type Hook = {
  id: string;
  name: string;
  url: string;
  events: string[];
  enabled: boolean;
  last_triggered_at?: string;
};
export default function WebhooksPage() {
  const client = useQueryClient();
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const hooks = useQuery({
    queryKey: ["webhooks"],
    queryFn: () => api<Hook[]>("/webhooks/"),
  });
  async function create(form: FormData) {
    setError("");
    try {
      await api("/webhooks/", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          url: form.get("url"),
          secret: form.get("secret"),
          events: String(form.get("events"))
            .split(",")
            .map((item) => item.trim())
            .filter(Boolean),
          enabled: true,
        }),
      });
      setShow(false);
      client.invalidateQueries({ queryKey: ["webhooks"] });
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not create webhook",
      );
    }
  }
  return (
    <AppShell
      title="Webhooks"
      actions={
        <Button onClick={() => setShow(!show)}>
          <Plus size={16} />
          New webhook
        </Button>
      }
    >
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
            Endpoint URL
            <input
              name="url"
              type="url"
              className="mt-1 w-full rounded-md border border-line p-2"
              placeholder="https://..."
              required
            />
          </label>
          <label className="text-sm font-medium">
            Signing secret
            <input
              name="secret"
              type="password"
              className="mt-1 w-full rounded-md border border-line p-2"
              required
            />
          </label>
          <label className="text-sm font-medium">
            Events
            <input
              name="events"
              className="mt-1 w-full rounded-md border border-line p-2"
              defaultValue="run.succeeded,run.failed"
              required
            />
          </label>
          {error && (
            <p className="text-sm text-red-700 md:col-span-2">{error}</p>
          )}
          <div className="md:col-span-2">
            <Button type="submit">Create webhook</Button>
          </div>
        </form>
      )}
      {hooks.isLoading ? (
        <LoadingRows />
      ) : hooks.error ? (
        <ErrorState message={(hooks.error as Error).message} />
      ) : hooks.data?.length ? (
        <div className="space-y-3">
          {hooks.data.map((hook) => (
            <article
              className="surface flex flex-wrap items-center justify-between gap-4 p-5"
              key={hook.id}
            >
              <div>
                <h2 className="font-medium">{hook.name}</h2>
                <p className="mt-1 text-sm text-slate-600">{hook.url}</p>
                <p className="mt-2 text-xs text-slate-500">
                  {hook.events.join(", ")}
                </p>
              </div>
              <Button
                variant="secondary"
                onClick={async () => {
                  await api(`/webhooks/${hook.id}/test/`, { method: "POST" });
                }}
              >
                <Send size={15} />
                Test
              </Button>
            </article>
          ))}
        </div>
      ) : (
        <EmptyState
          title="No webhooks"
          body="Add an endpoint to receive signed run and dataset events."
        />
      )}
    </AppShell>
  );
}
