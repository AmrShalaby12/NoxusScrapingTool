"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ClipboardPaste, Database, Play, Upload, Users } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { EmptyState, ErrorState, LoadingRows, StatusBadge } from "@/components/page-parts";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import {
  importContacts,
  parseLinkedInLinks,
  parseCsv,
  type ContactList,
  type ImportTotals,
  type RefreshRun,
} from "@/lib/refresh";

const inputClass =
  "h-10 w-full rounded-md border border-line px-3 text-sm outline-none focus:border-accent";

function CreateList({ onCreated }: { onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [legalBasis, setLegalBasis] = useState("");
  const [retention, setRetention] = useState(365);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      await api("/contact-lists", {
        method: "POST",
        body: JSON.stringify({
          name,
          legal_basis: legalBasis,
          retention_days: retention,
        }),
      });
      setOpen(false);
      setName("");
      setLegalBasis("");
      onCreated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the list");
    } finally {
      setBusy(false);
    }
  }

  if (!open) return <Button onClick={() => setOpen(true)}>New list</Button>;
  return (
    <div className="surface mb-6 p-5">
      <h2 className="font-semibold">New contact list</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <label className="block">
          <span className="text-sm font-medium">Name</span>
          <input
            className={`mt-2 ${inputClass}`}
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Candidate database"
          />
        </label>
        <label className="block">
          <span className="text-sm font-medium">Retention (days)</span>
          <input
            type="number"
            min={0}
            className={`mt-2 ${inputClass}`}
            value={retention}
            onChange={(event) => setRetention(Number(event.target.value))}
          />
        </label>
      </div>
      <label className="mt-4 block">
        <span className="text-sm font-medium">Legal basis</span>
        <span className="mt-0.5 block text-xs text-slate-500">
          Why your organization may hold and refresh records about these people.
          Stored with the list.
        </span>
        <textarea
          className="mt-2 min-h-20 w-full rounded-md border border-line p-3 text-sm outline-none focus:border-accent"
          value={legalBasis}
          onChange={(event) => setLegalBasis(event.target.value)}
          placeholder="Recruitment records held under legitimate interest; candidates informed at intake."
        />
      </label>
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      <div className="mt-4 flex gap-2">
        <Button onClick={submit} disabled={busy || name.length < 2}>
          Create list
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

function ImportPanel({ list, onDone }: { list: ContactList; onDone: () => void }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [linksOpen, setLinksOpen] = useState(false);
  const [links, setLinks] = useState("");
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(
    null,
  );
  const [totals, setTotals] = useState<ImportTotals | null>(null);
  const [error, setError] = useState("");

  async function upload(file: File) {
    setError("");
    setTotals(null);
    try {
      const text = await file.text();
      const records = file.name.endsWith(".json")
        ? (JSON.parse(text) as { profile_url: string }[])
        : parseCsv(text);
      if (!records.length) {
        setError(
          "No rows found. A CSV needs a header row with a profile_url (or linkedin_url) column.",
        );
        return;
      }
      setProgress({ done: 0, total: records.length });
      const result = await importContacts(list.id, records, (done, total) =>
        setProgress({ done, total }),
      );
      setTotals(result);
      onDone();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Import failed");
    } finally {
      setProgress(null);
    }
  }

  async function importLinks() {
    const records = parseLinkedInLinks(links);
    if (!records.length) {
      setError("Paste at least one LinkedIn profile URL.");
      return;
    }
    setError("");
    setTotals(null);
    setProgress({ done: 0, total: records.length });
    try {
      const result = await importContacts(list.id, records, (done, total) =>
        setProgress({ done, total }),
      );
      setTotals(result);
      setLinks("");
      setLinksOpen(false);
      onDone();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Import failed");
    } finally {
      setProgress(null);
    }
  }

  return (
    <div className="mt-4 border-t border-line pt-4">
      <input
        ref={fileInput}
        type="file"
        accept=".csv,.json"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) upload(file);
          event.target.value = "";
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="secondary"
          onClick={() => fileInput.current?.click()}
          disabled={Boolean(progress)}
        >
          <Upload size={15} />
          Import CSV or JSON
        </Button>
        <Button
          variant="secondary"
          onClick={() => setLinksOpen((open) => !open)}
          disabled={Boolean(progress)}
        >
          <ClipboardPaste size={15} />
          Paste LinkedIn links
        </Button>
        {progress && (
          <span className="text-sm text-slate-600">
            {progress.done.toLocaleString()} / {progress.total.toLocaleString()} rows
          </span>
        )}
      </div>
      {linksOpen && (
        <div className="mt-4 rounded-md border border-line bg-slate-50 p-4">
          <label className="block text-sm font-medium" htmlFor={`links-${list.id}`}>
            LinkedIn profile links
          </label>
          <p className="mt-1 text-xs text-slate-500">
            Paste one <span className="font-mono">linkedin.com/in/...</span> link per line.
            Duplicate links are safely ignored.
          </p>
          <textarea
            id={`links-${list.id}`}
            className="mt-3 min-h-32 w-full rounded-md border border-line p-3 font-mono text-sm outline-none focus:border-accent"
            value={links}
            onChange={(event) => setLinks(event.target.value)}
            placeholder={"https://www.linkedin.com/in/ada-lovelace\nhttps://www.linkedin.com/in/grace-hopper"}
          />
          <div className="mt-3 flex items-center gap-3">
            <Button onClick={importLinks} disabled={Boolean(progress) || !links.trim()}>
              Add {parseLinkedInLinks(links).length.toLocaleString()} links
            </Button>
            <Button variant="ghost" onClick={() => setLinksOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {progress && (
        <div className="mt-3 h-1.5 w-full overflow-hidden rounded bg-slate-100">
          <div
            className="h-full bg-accent transition-all"
            style={{ width: `${(progress.done / progress.total) * 100}%` }}
          />
        </div>
      )}
      {totals && (
        <div className="mt-3 rounded-md border border-line bg-slate-50 p-3 text-sm">
          <p>
            <strong>{totals.created.toLocaleString()}</strong> added,{" "}
            <strong>{totals.updated.toLocaleString()}</strong> already present,{" "}
            <strong>{totals.rejected.toLocaleString()}</strong> rejected.
          </p>
          {totals.samples.length > 0 && (
            <ul className="mt-2 space-y-0.5 text-xs text-slate-500">
              {totals.samples.map((sample) => (
                <li key={sample.index}>
                  Row {sample.index + 2}: {sample.reason}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
    </div>
  );
}

function StartRun({ list }: { list: ContactList }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [maxTasks, setMaxTasks] = useState(500);
  const [policy, setPolicy] = useState("newest_wins");
  const [pace, setPace] = useState(20);
  const [dailyLimit, setDailyLimit] = useState(200);
  const [staleDays, setStaleDays] = useState(30);
  const [includeAll, setIncludeAll] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const run = await api<RefreshRun>("/refresh-runs", {
        method: "POST",
        body: JSON.stringify({
          name: `${list.name} refresh`,
          contact_list_id: list.id,
          merge_policy: policy,
          min_seconds_between_profiles: pace,
          daily_limit: dailyLimit,
          max_tasks: maxTasks,
          only_stale_days: includeAll ? null : staleDays,
        }),
      });
      router.push(`/refresh/${run.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the queue");
      setBusy(false);
    }
  }

  if (!open)
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Play size={15} />
        Start refresh
      </Button>
    );
  return (
    <div className="mt-4 border-t border-line pt-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <label className="block">
          <span className="text-sm font-medium">Contacts this pass</span>
          <input
            type="number"
            min={1}
            max={50000}
            className={`mt-2 ${inputClass}`}
            value={maxTasks}
            onChange={(event) => setMaxTasks(Number(event.target.value))}
          />
        </label>
        <label className="flex items-center gap-2 self-end pb-2 text-sm sm:col-span-2 lg:col-span-1">
          <input
            type="checkbox"
            checked={includeAll}
            onChange={(event) => setIncludeAll(event.target.checked)}
          />
          Re-run every contact in this list
        </label>
        <label className="block">
          <span className="text-sm font-medium">Only older than (days)</span>
          <input
            type="number"
            min={0}
            className={`mt-2 ${inputClass}`}
            value={staleDays}
            onChange={(event) => setStaleDays(Number(event.target.value))}
            disabled={includeAll}
          />
        </label>
        <label className="block">
          <span className="text-sm font-medium">When values differ</span>
          <select
            className={`mt-2 ${inputClass}`}
            value={policy}
            onChange={(event) => setPolicy(event.target.value)}
          >
            <option value="newest_wins">Take the new value</option>
            <option value="fill_empty_only">Only fill what is missing</option>
            <option value="manual_review">Hold for my review</option>
          </select>
        </label>
        <label className="block">
          <span className="text-sm font-medium">Seconds between profiles</span>
          <input
            type="number"
            min={5}
            className={`mt-2 ${inputClass}`}
            value={pace}
            onChange={(event) => setPace(Number(event.target.value))}
          />
        </label>
        <label className="block">
          <span className="text-sm font-medium">Daily limit</span>
          <input
            type="number"
            min={1}
            className={`mt-2 ${inputClass}`}
            value={dailyLimit}
            onChange={(event) => setDailyLimit(Number(event.target.value))}
          />
        </label>
      </div>
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      <div className="mt-4 flex gap-2">
        <Button onClick={submit} disabled={busy}>
          Create queue
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
      {includeAll && (
        <p className="mt-3 text-xs text-slate-500">
          This starts a new pass over the same saved links, including contacts refreshed recently.
        </p>
      )}
    </div>
  );
}

export default function RefreshPage() {
  const queryClient = useQueryClient();
  const lists = useQuery({
    queryKey: ["contact-lists"],
    queryFn: () => api<ContactList[]>("/contact-lists"),
  });
  const runs = useQuery({
    queryKey: ["refresh-runs"],
    queryFn: () => api<RefreshRun[]>("/refresh-runs"),
  });
  const refetch = () => {
    queryClient.invalidateQueries({ queryKey: ["contact-lists"] });
    queryClient.invalidateQueries({ queryKey: ["refresh-runs"] });
  };

  return (
    <AppShell
      title="Data refresh"
      actions={<CreateList onCreated={refetch} />}
    >
      <p className="mb-6 max-w-3xl text-sm leading-6 text-slate-600">
        Add LinkedIn profile links directly or import a file. Each queue opens one saved
        profile in your signed-in browser tab and updates the visible bio, experience,
        education, and skills. You can create another pass over the same list whenever
        you need it.
      </p>
      {lists.isLoading ? (
        <LoadingRows />
      ) : lists.error ? (
        <ErrorState message={(lists.error as Error).message} />
      ) : !lists.data?.length ? (
        <EmptyState
          title="No contact list yet"
          body="Create a list, import your records, then refresh them through your own signed-in browser tab."
        />
      ) : (
        <div className="space-y-5">
          {lists.data.map((list) => (
            <section className="surface p-5" key={list.id}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <h2 className="flex items-center gap-2 font-semibold">
                    <Database size={17} className="text-slate-400" />
                    {list.name}
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">{list.legal_basis}</p>
                  <div className="mt-3 flex flex-wrap gap-4 text-sm text-slate-600">
                    <span className="flex items-center gap-1.5">
                      <Users size={14} />
                      {list.contact_count.toLocaleString()} contacts
                    </span>
                    <span>
                      {list.never_refreshed_count.toLocaleString()} never refreshed
                    </span>
                    <span>Retention {list.retention_days || "unlimited"} days</span>
                  </div>
                </div>
                <StartRun list={list} />
              </div>
              <ImportPanel list={list} onDone={refetch} />
            </section>
          ))}
        </div>
      )}

      <h2 className="mb-3 mt-8 font-semibold">Refresh queues</h2>
      {runs.isLoading ? (
        <LoadingRows />
      ) : !runs.data?.length ? (
        <p className="surface p-6 text-center text-sm text-slate-500">
          No queue has been created yet.
        </p>
      ) : (
        <div className="surface divide-y divide-line">
          {runs.data.map((run) => (
            <Link
              className="flex flex-wrap items-center justify-between gap-3 p-4 hover:bg-slate-50"
              href={`/refresh/${run.id}`}
              key={run.id}
            >
              <div className="min-w-0">
                <p className="font-medium">{run.name}</p>
                <p className="text-sm text-slate-500">
                  {run.completed_tasks.toLocaleString()} of{" "}
                  {run.total_tasks.toLocaleString()} &middot;{" "}
                  {run.updated_count.toLocaleString()} updated
                </p>
              </div>
              <StatusBadge value={run.status} />
            </Link>
          ))}
        </div>
      )}
    </AppShell>
  );
}
