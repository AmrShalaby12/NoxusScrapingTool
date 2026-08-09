"use client";
import { Pause, Play, Plus } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import {
  EmptyState,
  ErrorState,
  LoadingRows,
  StatusBadge,
} from "@/components/page-parts";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";

type Actor = {
  id: string;
  name: string;
  versions: { id: string; version: string }[];
};
type Schedule = {
  id: string;
  name: string;
  cron_expression: string;
  run_at?: string;
  timezone: string;
  enabled: boolean;
  next_run_at?: string;
};
export default function SchedulesPage() {
  const client = useQueryClient();
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const schedules = useQuery({
    queryKey: ["schedules"],
    queryFn: () => api<Schedule[]>("/schedules/"),
  });
  const actors = useQuery({
    queryKey: ["actors"],
    queryFn: () => api<Actor[]>("/actors"),
  });
  async function create(form: FormData) {
    setError("");
    try {
      await api("/schedules/", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          actor_version_id: form.get("actor_version_id"),
          cron_expression: form.get("cron"),
          timezone: form.get("timezone"),
          input: JSON.parse(String(form.get("input") || "{}")),
          enabled: true,
        }),
      });
      setShow(false);
      client.invalidateQueries({ queryKey: ["schedules"] });
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not create schedule",
      );
    }
  }
  return (
    <AppShell
      title="Schedules"
      actions={
        <Button onClick={() => setShow(!show)}>
          <Plus size={16} />
          New schedule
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
              className="mt-1 w-full rounded-md border border-line p-2"
              name="name"
              required
            />
          </label>
          <label className="text-sm font-medium">
            Actor version
            <select
              className="mt-1 w-full rounded-md border border-line p-2"
              name="actor_version_id"
              required
            >
              {actors.data?.flatMap((actor) =>
                actor.versions.map((version) => (
                  <option key={version.id} value={version.id}>
                    {actor.name} {version.version}
                  </option>
                )),
              )}
            </select>
          </label>
          <label className="text-sm font-medium">
            Cron expression
            <input
              className="mt-1 w-full rounded-md border border-line p-2"
              name="cron"
              defaultValue="0 9 * * 1-5"
              required
            />
          </label>
          <label className="text-sm font-medium">
            Timezone
            <select
              className="mt-1 w-full rounded-md border border-line p-2"
              name="timezone"
              defaultValue="UTC"
            >
              <option>UTC</option>
              <option>Africa/Cairo</option>
              <option>America/New_York</option>
              <option>Europe/London</option>
            </select>
          </label>
          <label className="text-sm font-medium md:col-span-2">
            Actor input JSON
            <textarea
              className="mt-1 min-h-24 w-full rounded-md border border-line p-2 font-mono text-xs"
              name="input"
              defaultValue={'{"urls": ["https://example.com"]}'}
            />
          </label>
          {error && (
            <p className="text-sm text-red-700 md:col-span-2">{error}</p>
          )}
          <div className="md:col-span-2">
            <Button type="submit">Save schedule</Button>
          </div>
        </form>
      )}
      {schedules.isLoading ? (
        <LoadingRows />
      ) : schedules.error ? (
        <ErrorState message={(schedules.error as Error).message} />
      ) : schedules.data?.length ? (
        <div className="surface overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="border-b border-line bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Schedule</th>
                <th className="px-4 py-3">When</th>
                <th className="px-4 py-3">Next run</th>
                <th className="px-4 py-3">State</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {schedules.data.map((schedule) => (
                <tr
                  className="border-b border-line last:border-0"
                  key={schedule.id}
                >
                  <td className="px-4 py-3 font-medium">{schedule.name}</td>
                  <td className="px-4 py-3">
                    <div>
                      {schedule.cron_expression || formatDate(schedule.run_at)}
                    </div>
                    <div className="text-xs text-slate-500">
                      {schedule.timezone}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    {formatDate(schedule.next_run_at)}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      value={schedule.enabled ? "enabled" : "paused"}
                    />
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label="Toggle schedule"
                      title="Toggle schedule"
                      onClick={async () => {
                        await api(`/schedules/${schedule.id}/toggle/`, {
                          method: "POST",
                        });
                        client.invalidateQueries({ queryKey: ["schedules"] });
                      }}
                    >
                      {schedule.enabled ? (
                        <Pause size={16} />
                      ) : (
                        <Play size={16} />
                      )}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState
          title="No schedules"
          body="Create a cron or one-time schedule for an approved Actor."
        />
      )}
    </AppShell>
  );
}
