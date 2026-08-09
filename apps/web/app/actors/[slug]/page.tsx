"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  CheckCircle2,
  ExternalLink,
  Loader2,
  Play,
  Star,
  Terminal,
  Users,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows } from "@/components/page-parts";
import { compact } from "@/components/store-card";
import { api } from "@/lib/api";
import {
  cancelCapture,
  collectCapture,
  detectHelper,
  onHelperStatus,
  startCapture,
  type CaptureSession,
  type HelperState,
} from "@/lib/browser-helper";

type Schema = {
  schema: {
    properties?: Record<
      string,
      {
        type?: string;
        title?: string;
        default?: unknown;
        description?: string;
        enum?: string[];
      }
    >;
    required?: string[];
  };
};
type Actor = {
  slug: string;
  name: string;
  description: string;
  namespace: string;
  author_name: string;
  store_handle: string;
  categories: string[];
  versions: {
    id: string;
    version: string;
    readme: string;
    manifest: {
      requires_interactive_signin?: boolean;
      supports_scheduling?: boolean;
    };
    input_schema?: Schema;
  }[];
};
type Review = {
  id: string;
  rating: number;
  comment: string;
  author: string;
  created_at: string;
};

export default function ActorDetailPage() {
  const { slug } = useParams<{ slug: string }>();
  const router = useRouter();
  const query = useQuery({
    queryKey: ["actor", slug],
    queryFn: () => api<Actor>(`/actors/${slug}`),
  });
  const stats = useQuery({
    queryKey: ["actor-store", slug],
    queryFn: () =>
      api<
        {
          slug: string;
          total_runs: number;
          monthly_users: number;
          rating_average: number | null;
          rating_count: number;
        }[]
      >(`/store?search=${encodeURIComponent(String(slug))}`),
  });
  const reviews = useQuery({
    queryKey: ["actor-reviews", slug],
    queryFn: () => api<Review[]>(`/actors/${slug}/reviews`),
  });
  const actor = query.data;
  const card = (stats.data || []).find((item) => item.slug === slug);
  const [versionIndex, setVersionIndex] = useState(0);
  const version = actor?.versions[versionIndex];
  const interactive = Boolean(version?.manifest.requires_interactive_signin);
  const properties = useMemo(
    () => version?.input_schema?.schema.properties || {},
    [version],
  );
  const initial = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(properties).map(([key, field]) => [
          key,
          field.default ?? (field.type === "array" ? [] : ""),
        ]),
      ),
    [properties],
  );
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [helperReady, setHelperReady] = useState<boolean | null>(null);
  const [state, setState] = useState<HelperState>("idle");
  const [message, setMessage] = useState("");
  const [sessionInfo, setSessionInfo] = useState<CaptureSession | null>(null);
  const sessionRef = useRef<CaptureSession | null>(null);
  sessionRef.current = sessionInfo;

  useEffect(() => {
    if (interactive) detectHelper().then(setHelperReady);
  }, [interactive]);

  const finish = useCallback(
    (runId: string) => router.push(`/runs/${runId}`),
    [router],
  );

  useEffect(
    () =>
      onHelperStatus((nextState, nextMessage) => {
        setState(nextState);
        setMessage(nextMessage);
        if (nextState === "failed") setError(nextMessage);
        if (nextState === "completed" && sessionRef.current)
          finish(sessionRef.current.run_id);
      }),
    [finish],
  );

  function configuredInput() {
    const input: Record<string, unknown> = { ...initial, ...values };
    Object.entries(properties).forEach(([key, field]) => {
      if (field.type === "array" && typeof input[key] === "string")
        input[key] = String(input[key])
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean);
      if (field.type === "integer") input[key] = Number(input[key]) || 0;
    });
    return input;
  }

  async function run() {
    if (!actor || !version) return;
    setBusy(true);
    setError("");
    try {
      if (interactive && helperReady) {
        const created = await startCapture(actor.slug, configuredInput());
        setSessionInfo(created);
        setState("awaiting_login");
        return;
      }
      const created = await api<{ id: string }>(`/actors/${actor.slug}/runs`, {
        method: "POST",
        body: JSON.stringify({
          version: version.version,
          input: configuredInput(),
        }),
      });
      router.push(`/runs/${created.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start run");
    } finally {
      setBusy(false);
    }
  }

  const canCollect =
    Boolean(sessionInfo) &&
    ["awaiting_login", "signed_in", "failed"].includes(state);

  return (
    <AppShell title={actor?.name || "Actor"}>
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error || !actor ? (
        <ErrorState
          message={(query.error as Error)?.message || "Actor not found"}
        />
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
          <section>
            <p className="font-mono text-xs text-slate-500">
              {actor.store_handle}
            </p>
            <p className="mt-2 max-w-3xl text-slate-600">{actor.description}</p>
            <div className="mt-3 flex flex-wrap items-center gap-4 text-sm text-slate-500">
              <span>by {actor.author_name}</span>
              {card && (
                <>
                  {card.rating_average !== null && (
                    <span className="flex items-center gap-1.5">
                      <Star size={14} />
                      {card.rating_average.toFixed(1)} ({card.rating_count})
                    </span>
                  )}
                  <span className="flex items-center gap-1.5">
                    <Users size={14} />
                    {compact(card.monthly_users)} monthly users
                  </span>
                  <span>{compact(card.total_runs)} runs</span>
                </>
              )}
              {actor.categories.map((category) => (
                <span
                  key={category}
                  className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600"
                >
                  {category}
                </span>
              ))}
            </div>

            {interactive && (
              <div
                className={`mt-5 rounded-md border p-4 text-sm ${
                  helperReady
                    ? "border-blue-200 bg-blue-50 text-blue-900"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                {helperReady ? (
                  <>
                    This Actor runs in your own browser. Noxus opens LinkedIn in a
                    tab beside this one, in the Chrome profile you are already
                    signed in to, so &ldquo;Continue with Google&rdquo; is a single
                    click. Noxus never receives your credentials or cookies.
                  </>
                ) : helperReady === false ? (
                  <>
                    <p className="font-medium">
                      The Noxus Browser Helper is not installed.
                    </p>
                    <p className="mt-1 leading-6">
                      Without it, this Actor falls back to a separate Chromium
                      window that has none of your sessions. Open{" "}
                      <span className="font-mono">chrome://extensions</span>, turn
                      on Developer mode, choose <strong>Load unpacked</strong>, and
                      select{" "}
                      <span className="font-mono">apps/browser-extension</span>,
                      then reload this page.
                    </p>
                  </>
                ) : (
                  "Checking for the Noxus Browser Helper..."
                )}
              </div>
            )}

            {(state !== "idle" || sessionInfo) && (
              <div className="surface mt-5 p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="flex items-center gap-2 text-sm">
                    {state === "collecting" && (
                      <Loader2 size={15} className="animate-spin text-slate-500" />
                    )}
                    {state === "completed" && (
                      <CheckCircle2 size={15} className="text-green-600" />
                    )}
                    {message}
                  </p>
                  {canCollect && (
                    <Button onClick={() => sessionInfo && collectCapture(sessionInfo)}>
                      Collect visible results
                    </Button>
                  )}
                </div>
                {sessionInfo && (
                  <p className="mt-3 truncate text-xs text-slate-500">
                    <Link
                      href={sessionInfo.target_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                    >
                      {sessionInfo.summary} <ExternalLink size={11} />
                    </Link>
                  </p>
                )}
              </div>
            )}

            <div className="mt-6 border-b border-line">
              <div className="flex gap-5">
                <button className="border-b-2 border-ink pb-3 text-sm font-medium">
                  Configure
                </button>
              </div>
            </div>
            <div className="mt-6 space-y-4">
              {Object.entries(properties).map(([key, field]) => (
                <label className="block" key={key}>
                  <span className="text-sm font-medium">
                    {field.title || key}
                    {version?.input_schema?.schema.required?.includes(key) && (
                      <span className="text-red-600"> *</span>
                    )}
                  </span>
                  <span className="mt-1 block text-xs text-slate-500">
                    {field.description}
                  </span>
                  {field.type === "array" ? (
                    <textarea
                      className="mt-2 min-h-24 w-full rounded-md border border-line p-3 text-sm"
                      placeholder="One value per line"
                      onChange={(event) =>
                        setValues({ ...values, [key]: event.target.value })
                      }
                    />
                  ) : field.enum ? (
                    <select
                      className="mt-2 h-10 w-full rounded-md border border-line px-3 text-sm"
                      value={String(values[key] ?? initial[key] ?? "")}
                      onChange={(event) =>
                        setValues({ ...values, [key]: event.target.value })
                      }
                    >
                      {field.enum.map((option) => (
                        <option value={option} key={option}>
                          {option.replace(/_/g, " ")}
                        </option>
                      ))}
                    </select>
                  ) : field.type === "boolean" ? (
                    <input
                      type="checkbox"
                      className="mt-2 block"
                      checked={Boolean(values[key] ?? initial[key])}
                      onChange={(event) =>
                        setValues({ ...values, [key]: event.target.checked })
                      }
                    />
                  ) : (
                    <input
                      className="mt-2 h-10 w-full rounded-md border border-line px-3 text-sm"
                      type={field.type === "integer" ? "number" : "text"}
                      value={String(values[key] ?? initial[key] ?? "")}
                      onChange={(event) =>
                        setValues({
                          ...values,
                          [key]:
                            field.type === "integer"
                              ? Number(event.target.value)
                              : event.target.value,
                        })
                      }
                    />
                  )}
                </label>
              ))}
            </div>
            {error && <p className="mt-4 text-sm text-red-700">{error}</p>}
            <div className="mt-6 flex gap-2">
              <Button onClick={run} disabled={busy}>
                <Play size={16} />
                {busy ? "Starting..." : interactive ? "Open LinkedIn and run" : "Run Actor"}
              </Button>
              {sessionInfo && (
                <Button
                  variant="ghost"
                  onClick={() => {
                    cancelCapture();
                    setSessionInfo(null);
                    setState("idle");
                    setMessage("");
                  }}
                >
                  Cancel
                </Button>
              )}
            </div>
          </section>
          <aside className="h-fit space-y-6">
            <div className="surface p-5">
              <label className="text-sm font-medium">
                Version
                <select
                  className="mt-2 w-full rounded-md border border-line p-2"
                  value={versionIndex}
                  onChange={(event) => setVersionIndex(Number(event.target.value))}
                >
                  {actor.versions.map((item, index) => (
                    <option value={index} key={item.id}>
                      {item.version}
                    </option>
                  ))}
                </select>
              </label>
              <div className="mt-6 flex items-center gap-2 text-sm font-medium">
                <Terminal size={16} />
                API example
              </div>
              <pre className="mt-2 overflow-x-auto rounded bg-midnight p-3 text-xs text-slate-200">{`curl -X POST /api/v1/actors/${actor.slug}/runs`}</pre>
              <p className="mt-6 whitespace-pre-line text-sm leading-6 text-slate-600">
                {version?.readme}
              </p>
            </div>
            <div className="surface p-5">
              <p className="text-sm font-medium">Reviews</p>
              {reviews.data?.length ? (
                <ul className="mt-3 space-y-3">
                  {reviews.data.map((review) => (
                    <li className="border-b border-line pb-3 last:border-0" key={review.id}>
                      <p className="flex items-center gap-1 text-sm">
                        <Star size={13} /> {review.rating}
                        <span className="ml-2 text-xs text-slate-500">
                          {review.author}
                        </span>
                      </p>
                      {review.comment && (
                        <p className="mt-1 text-sm text-slate-600">{review.comment}</p>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-slate-500">
                  No reviews yet. Run this Actor once to leave one.
                </p>
              )}
            </div>
          </aside>
        </div>
      )}
    </AppShell>
  );
}
