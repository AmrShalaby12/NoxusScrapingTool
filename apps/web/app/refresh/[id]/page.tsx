"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Loader2,
  Pause,
  Play,
  SkipForward,
  TriangleAlert,
} from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ErrorState, LoadingRows, StatusBadge } from "@/components/page-parts";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import {
  collectCapture,
  detectHelper,
  onHelperStatus,
  type CaptureSession,
} from "@/lib/browser-helper";
import type { ContactChange, NextStep, RefreshResult, RefreshRun } from "@/lib/refresh";

type Phase =
  | "idle"
  | "claiming"
  | "awaiting_login"
  | "collecting"
  | "waiting"
  | "blocked"
  | "done";

function preview(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value))
    return value.length ? `${value.length} item(s): ${value[0]}…` : "—";
  const text = String(value);
  return text.length > 90 ? `${text.slice(0, 90)}…` : text;
}

export default function RefreshRunPage() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [auto, setAuto] = useState(false);
  const [countdown, setCountdown] = useState(0);
  const [current, setCurrent] = useState<{
    capture: CaptureSession;
    position: number;
    total: number;
  } | null>(null);
  const [localSessionReady, setLocalSessionReady] = useState(false);
  const collectorModeRef = useRef<"helper" | "local">("helper");
  const currentRef = useRef(current);
  currentRef.current = current;
  const autoRef = useRef(auto);
  autoRef.current = auto;

  const run = useQuery({
    queryKey: ["refresh-run", id],
    queryFn: () => api<RefreshRun>(`/refresh-runs/${id}`),
    refetchInterval: 5000,
  });
  const changes = useQuery({
    queryKey: ["refresh-changes", id],
    queryFn: () => api<ContactChange[]>(`/refresh-runs/${id}/changes`),
  });
  const [helperReady, setHelperReady] = useState<boolean | null>(null);
  useEffect(() => {
    detectHelper().then(setHelperReady);
  }, []);

  const refresh = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["refresh-run", id] });
    queryClient.invalidateQueries({ queryKey: ["refresh-changes", id] });
  }, [queryClient, id]);

  const claim = useCallback(async () => {
    collectorModeRef.current = "helper";
    setError("");
    setPhase("claiming");
    try {
      const step = await api<NextStep>(`/refresh-runs/${id}/next`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (step.status === "ready") {
        setCurrent({
          capture: step.capture,
          position: step.position,
          total: step.total,
        });
        setPhase("collecting");
        setMessage(`Opening ${step.capture.summary} in your LinkedIn tab.`);
        collectCapture(step.capture);
        return;
      }
      setCurrent(null);
      if (step.status === "waiting") {
        setPhase("waiting");
        setCountdown(step.wait_seconds);
        setMessage(`Pacing: next profile in ${step.wait_seconds}s.`);
      } else if (step.status === "daily_limit_reached") {
        setPhase("blocked");
        setAuto(false);
        setMessage(
          `Daily limit of ${step.daily_limit} reached. The queue resumes tomorrow.`,
        );
      } else {
        setPhase("done");
        setAuto(false);
        setMessage("Every contact in this pass has been refreshed.");
      }
      refresh();
    } catch (reason) {
      setPhase("blocked");
      setAuto(false);
      setError(reason instanceof Error ? reason.message : "Could not claim the next contact");
      refresh();
    }
  }, [id, refresh]);

  async function setUpLocalSession() {
    setError("");
    setPhase("awaiting_login");
    setMessage("A dedicated LinkedIn browser window is opening. Complete sign-in there.");
    try {
      const result = await api<{ connected: boolean; message: string }>(
        `/refresh-runs/${id}/local-session`,
        { method: "POST", body: JSON.stringify({}) },
      );
      setLocalSessionReady(result.connected);
      setPhase("idle");
      setMessage(result.message);
    } catch (reason) {
      setPhase("blocked");
      setError(reason instanceof Error ? reason.message : "Could not prepare the local browser.");
    }
  }

  async function collectLocally() {
    collectorModeRef.current = "local";
    setError("");
    setPhase("collecting");
    setMessage("Reading the next profile in the dedicated LinkedIn browser window.");
    try {
      const result = await api<
        | RefreshResult
        | { status: "waiting"; wait_seconds: number }
        | { status: "daily_limit_reached"; daily_limit: number }
        | { status: "completed" }
      >(`/refresh-runs/${id}/collect-local`, { method: "POST", body: JSON.stringify({}) });
      if (result.status === "waiting") {
        setPhase("waiting");
        setCountdown(result.wait_seconds);
        setMessage(`Pacing: next profile in ${result.wait_seconds}s.`);
      } else if (result.status === "daily_limit_reached") {
        setPhase("blocked");
        setAuto(false);
        setMessage(`Daily limit of ${result.daily_limit} reached. The queue resumes tomorrow.`);
      } else if (result.status === "completed") {
        setPhase("done");
        setAuto(false);
        setMessage("Every contact in this pass has been refreshed.");
      } else {
        const accessLimited = result.status === "access_limited";
        if (accessLimited) setAuto(false);
        if (!accessLimited && autoRef.current) {
          const waitSeconds = Math.max(1, data?.min_seconds_between_profiles || 5);
          setPhase("waiting");
          setCountdown(waitSeconds);
          setMessage(`Saved profile. Continuing in ${waitSeconds}s.`);
        } else {
          setPhase(accessLimited ? "blocked" : "idle");
        }
        setMessage(
          accessLimited
            ? result.reason || "LinkedIn access is limited; resolve it in the local browser."
            : autoRef.current
              ? `Saved profile. Continuing in ${Math.max(1, data?.min_seconds_between_profiles || 5)}s.`
              : "Profile saved to the refresh queue.",
        );
      }
      refresh();
    } catch (reason) {
      setPhase("blocked");
      setAuto(false);
      setError(reason instanceof Error ? reason.message : "Could not collect this profile.");
      refresh();
    }
  }

  // The helper reports back through the same channel the search page uses.
  useEffect(
    () =>
      onHelperStatus((state, text) => {
        if (state === "awaiting_login") {
          setPhase("awaiting_login");
          setMessage(text);
        } else if (state === "failed") {
          setPhase("blocked");
          setAuto(false);
          setError(text);
          refresh();
        } else if (state === "completed" && currentRef.current) {
          setMessage(`Saved ${currentRef.current.capture.summary}.`);
          setCurrent(null);
          setPhase("idle");
          refresh();
          if (autoRef.current) setTimeout(claim, 400);
        }
      }),
    [claim, refresh],
  );

  // Countdown during the pacing gap; continue through the chosen local/helper
  // collector when automatic mode is enabled.
  useEffect(() => {
    if (phase !== "waiting" || countdown <= 0) return;
    const timer = setTimeout(() => {
      const next = countdown - 1;
      setCountdown(next);
      if (next <= 0 && autoRef.current) {
        if (collectorModeRef.current === "local") collectLocally();
        else claim();
      }
      else if (next > 0) setMessage(`Pacing: next profile in ${next}s.`);
    }, 1000);
    return () => clearTimeout(timer);
  }, [phase, countdown, claim]);

  async function control(action: "pause" | "resume" | "cancel") {
    setError("");
    setAuto(false);
    try {
      await api(`/refresh-runs/${id}/${action}`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setPhase("idle");
      setCurrent(null);
      refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action failed");
    }
  }

  async function skip() {
    await api(`/refresh-runs/${id}/skip`, {
      method: "POST",
      body: JSON.stringify({ reason: "Skipped by operator" }),
    });
    setCurrent(null);
    setPhase("idle");
    refresh();
  }

  async function approve(changeId: string) {
    await api(`/contact-changes/${changeId}/approve`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    refresh();
  }

  const data = run.data;
  const percent = data?.total_tasks
    ? Math.round((data.completed_tasks / data.total_tasks) * 100)
    : 0;
  const busy = phase === "claiming" || phase === "collecting" || phase === "awaiting_login";
  const canStartWithHelper =
    Boolean(helperReady) &&
    !busy &&
    data?.status !== "paused" &&
    data?.status !== "completed" &&
    data?.status !== "cancelled";
  const canCollectLocally =
    !busy &&
    localSessionReady &&
    data?.status !== "paused" &&
    data?.status !== "completed" &&
    data?.status !== "cancelled";

  return (
    <AppShell title={data?.name || "Refresh queue"}>
      <Link
        href="/refresh"
        className="inline-flex items-center gap-2 text-sm text-slate-500 hover:text-ink"
      >
        <ArrowLeft size={15} /> Data refresh
      </Link>

      {run.isLoading ? (
        <div className="mt-4">
          <LoadingRows />
        </div>
      ) : run.error || !data ? (
        <div className="mt-4">
          <ErrorState message={(run.error as Error)?.message || "Queue not found"} />
        </div>
      ) : (
        <div className="mt-4 grid gap-6 xl:grid-cols-[1fr_340px]">
          <section>
            <div className="surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm text-slate-500">{data.contact_list_name}</p>
                  <p className="mt-1 text-2xl font-semibold">
                    {data.completed_tasks.toLocaleString()}{" "}
                    <span className="text-base font-normal text-slate-500">
                      of {data.total_tasks.toLocaleString()}
                    </span>
                  </p>
                </div>
                <StatusBadge value={data.status} />
              </div>
              <div className="mt-4 h-2 w-full overflow-hidden rounded bg-slate-100">
                <div
                  className="h-full bg-accent transition-all"
                  style={{ width: `${percent}%` }}
                />
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                {[
                  ["Updated", data.updated_count],
                  ["Unchanged", data.unchanged_count],
                  ["Skipped", data.skipped_count],
                  ["Failed", data.failed_count],
                ].map(([label, value]) => (
                  <div className="rounded-md bg-slate-50 p-3" key={label}>
                    <p className="text-xs text-slate-500">{label}</p>
                    <p className="mt-0.5 font-semibold">
                      {Number(value).toLocaleString()}
                    </p>
                  </div>
                ))}
              </div>

              {data.status === "paused" && data.paused_reason && (
                <div className="mt-4 flex gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                  <TriangleAlert size={17} className="shrink-0" />
                  {data.paused_reason}
                </div>
              )}
              {helperReady === false && (
                <div className="mt-4 rounded-md border border-blue-200 bg-blue-50 p-3 text-sm text-blue-950">
                  <strong>Local browser collection.</strong> Sign in once through the dedicated
                  browser window, then Noxus collects visible profile fields automatically—no
                  extension and no copy/paste required.
                </div>
              )}

              <div className="mt-5 flex flex-wrap items-center gap-2">
                <Button onClick={claim} disabled={!canStartWithHelper}>
                  {busy ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : (
                    <Play size={16} />
                  )}
                  {current ? "Collecting..." : "Refresh next contact"}
                </Button>
                {helperReady === false && (
                  <>
                    <Button variant="secondary" onClick={setUpLocalSession} disabled={busy}>
                      {phase === "awaiting_login" && <Loader2 size={16} className="animate-spin" />}
                      Set up LinkedIn session
                    </Button>
                    <Button onClick={collectLocally} disabled={!canCollectLocally}>
                      {phase === "collecting" && <Loader2 size={16} className="animate-spin" />}
                      Collect next profile
                    </Button>
                  </>
                )}
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={auto}
                    disabled={helperReady ? false : !localSessionReady}
                    onChange={(event) => {
                      setAuto(event.target.checked);
                      if (event.target.checked && !busy) {
                        if (helperReady) claim();
                        else collectLocally();
                      }
                    }}
                  />
                  Keep going automatically
                </label>
                {current && (
                  <Button variant="ghost" onClick={skip}>
                    <SkipForward size={15} />
                    Skip
                  </Button>
                )}
                {data.status === "paused" ? (
                  <Button variant="secondary" onClick={() => control("resume")}>
                    Resume
                  </Button>
                ) : (
                  <Button variant="secondary" onClick={() => control("pause")}>
                    <Pause size={15} />
                    Pause
                  </Button>
                )}
              </div>

              {(message || error) && (
                <p className="mt-4 flex items-center gap-2 text-sm">
                  {phase === "done" && (
                    <CheckCircle2 size={15} className="text-green-600" />
                  )}
                  {phase === "waiting" && <Loader2 size={15} className="animate-spin text-slate-400" />}
                  <span className={error ? "text-red-700" : "text-slate-600"}>
                    {error || message}
                  </span>
                </p>
              )}
              {current && (
                <p className="mt-2 text-xs text-slate-500">
                  Contact {current.position.toLocaleString()} of{" "}
                  {current.total.toLocaleString()} — {current.capture.summary}
                </p>
              )}
            </div>

            <h2 className="mb-3 mt-6 font-semibold">Changes</h2>
            {!changes.data?.length ? (
              <p className="surface p-6 text-center text-sm text-slate-500">
                Nothing has changed yet in this pass.
              </p>
            ) : (
              <div className="surface divide-y divide-line">
                {changes.data.slice(0, 100).map((change) => (
                  <div className="p-4" key={change.id}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-mono text-xs text-slate-500">
                        {change.profile_key}
                      </p>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                          {change.field}
                        </span>
                        {change.applied ? (
                          <span className="text-xs text-green-700">applied</span>
                        ) : (
                          <Button variant="secondary" onClick={() => approve(change.id)}>
                            Approve
                          </Button>
                        )}
                      </div>
                    </div>
                    <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
                      <p className="rounded bg-red-50 p-2 text-red-900">
                        {preview(change.old_value)}
                      </p>
                      <p className="rounded bg-emerald-50 p-2 text-emerald-900">
                        {preview(change.new_value)}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <aside className="surface h-fit p-5 text-sm">
            <h2 className="font-semibold">How this pass runs</h2>
            <dl className="mt-4 space-y-3 text-slate-600">
              <div className="flex justify-between gap-3">
                <dt>When values differ</dt>
                <dd className="text-right font-medium text-ink">
                  {
                    {
                      newest_wins: "Take the new value",
                      fill_empty_only: "Fill missing only",
                      manual_review: "Hold for review",
                    }[data.merge_policy]
                  }
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt>Pace</dt>
                <dd className="font-medium text-ink">
                  {data.min_seconds_between_profiles}s between profiles
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt>Daily limit</dt>
                <dd className="font-medium text-ink">{data.daily_limit}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt>Resumes at</dt>
                <dd className="font-medium text-ink">#{data.cursor + 1}</dd>
              </div>
            </dl>
            <p className="mt-5 border-t border-line pt-4 leading-6 text-slate-500">
              In local browser mode, Noxus uses a dedicated persistent Chromium
              session that you sign in to once. Each contact is then collected
              one at a time without copying fields. Closing this page is safe:
              the queue keeps its place. If LinkedIn shows a sign-in wall or
              checkpoint, the queue pauses instead of pushing through.
            </p>
          </aside>
        </div>
      )}
    </AppShell>
  );
}
