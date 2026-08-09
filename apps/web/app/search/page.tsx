"use client";

import Link from "next/link";
import {
  Briefcase,
  CheckCircle2,
  Download,
  ExternalLink,
  Loader2,
  Search as SearchIcon,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import {
  EmptyResults,
  JobResults,
  PeopleResults,
  type JobRecord,
  type PersonRecord,
} from "@/components/search-results";
import { api, download } from "@/lib/api";
import {
  cancelCapture,
  collectCapture,
  detectHelper,
  onHelperStatus,
  startCapture,
  type CaptureSession,
  type HelperState,
} from "@/lib/browser-helper";

type Mode = "jobs" | "people";

const DATE_POSTED = [
  ["any", "Any time"],
  ["past_24_hours", "Past 24 hours"],
  ["past_week", "Past week"],
  ["past_month", "Past month"],
] as const;

const EXPERIENCE = [
  ["internship", "Internship"],
  ["entry_level", "Entry level"],
  ["associate", "Associate"],
  ["mid_senior", "Mid-Senior"],
  ["director", "Director"],
  ["executive", "Executive"],
] as const;

const EMPLOYMENT = [
  ["full_time", "Full-time"],
  ["part_time", "Part-time"],
  ["contract", "Contract"],
  ["temporary", "Temporary"],
  ["internship", "Internship"],
] as const;

const WORKPLACE = [
  ["on_site", "On-site"],
  ["remote", "Remote"],
  ["hybrid", "Hybrid"],
] as const;

const DEGREES = [
  ["F", "1st"],
  ["S", "2nd"],
  ["O", "3rd+"],
] as const;

const STATE_LABEL: Record<HelperState, string> = {
  idle: "",
  starting: "Reserving the run...",
  awaiting_login: "LinkedIn is open in the tab beside this one. Sign in there, then collect.",
  signed_in: "LinkedIn is signed in. Collect the results when you are ready.",
  collecting: "Reading the visible results from your LinkedIn tab...",
  completed: "Results collected.",
  failed: "The browser helper could not finish.",
};

function Chips<T extends string>({
  label,
  options,
  selected,
  onChange,
}: {
  label: string;
  options: readonly (readonly [T, string])[];
  selected: T[];
  onChange: (value: T[]) => void;
}) {
  return (
    <div>
      <span className="text-sm font-medium">{label}</span>
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map(([value, text]) => {
          const active = selected.includes(value);
          return (
            <button
              type="button"
              key={value}
              onClick={() =>
                onChange(
                  active
                    ? selected.filter((item) => item !== value)
                    : [...selected, value],
                )
              }
              className={`rounded-md border px-3 py-1.5 text-[13px] transition ${
                active
                  ? "border-accent bg-blue-50 text-blue-700"
                  : "border-line text-slate-600 hover:border-slate-400"
              }`}
            >
              {text}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <label className="block">
      <span className="text-sm font-medium">{label}</span>
      {hint && <span className="mt-0.5 block text-xs text-slate-500">{hint}</span>}
      <span className="mt-2 block">{children}</span>
    </label>
  );
}

const inputClass =
  "h-10 w-full rounded-md border border-line px-3 text-sm outline-none focus:border-accent";

export default function SearchPage() {
  const [mode, setMode] = useState<Mode>("jobs");
  const [helperReady, setHelperReady] = useState<boolean | null>(null);
  const [state, setState] = useState<HelperState>("idle");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [sessionInfo, setSessionInfo] = useState<CaptureSession | null>(null);
  const [records, setRecords] = useState<(JobRecord & PersonRecord)[] | null>(null);
  const [datasetId, setDatasetId] = useState("");

  // Shared
  const [keywords, setKeywords] = useState("");
  const [city, setCity] = useState("");
  const [country, setCountry] = useState("");
  const [limit, setLimit] = useState(25);
  // Jobs
  const [datePosted, setDatePosted] = useState<string>("any");
  const [experience, setExperience] = useState<string[]>([]);
  const [employment, setEmployment] = useState<string[]>([]);
  const [workplace, setWorkplace] = useState<string[]>([]);
  const [easyApply, setEasyApply] = useState(false);
  const [sortBy, setSortBy] = useState("relevance");
  // People
  const [skills, setSkills] = useState("");
  const [company, setCompany] = useState("");
  const [degrees, setDegrees] = useState<string[]>([]);

  const sessionRef = useRef<CaptureSession | null>(null);
  sessionRef.current = sessionInfo;

  useEffect(() => {
    detectHelper().then(setHelperReady);
  }, []);

  const loadResults = useCallback(async (runId: string) => {
    const run = await api<{ dataset_id: string | null }>(`/runs/${runId}`);
    if (!run.dataset_id) return;
    setDatasetId(run.dataset_id);
    const items = await api<{ data: JobRecord & PersonRecord }[]>(
      `/datasets/${run.dataset_id}/items`,
    );
    setRecords(items.map((item) => item.data));
  }, []);

  useEffect(
    () =>
      onHelperStatus((nextState, nextMessage) => {
        setState(nextState);
        setMessage(nextMessage || STATE_LABEL[nextState]);
        if (nextState === "failed") setError(nextMessage);
        if (nextState === "completed" && sessionRef.current) {
          loadResults(sessionRef.current.run_id).catch((reason) =>
            setError(reason instanceof Error ? reason.message : String(reason)),
          );
        }
      }),
    [loadResults],
  );

  const slug = mode === "jobs" ? "linkedin-jobs-search" : "linkedin-people-search";

  const input = useMemo(() => {
    const shared = {
      keywords: keywords.trim(),
      city: city.trim(),
      country: country.trim(),
      limit,
    };
    if (mode === "jobs")
      return {
        ...shared,
        date_posted: datePosted,
        experience_levels: experience,
        employment_types: employment,
        workplace_types: workplace,
        easy_apply_only: easyApply,
        sort_by: sortBy,
      };
    return {
      ...shared,
      skills: skills
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean),
      current_company: company.trim(),
      network_depth: degrees,
    };
  }, [
    mode,
    keywords,
    city,
    country,
    limit,
    datePosted,
    experience,
    employment,
    workplace,
    easyApply,
    sortBy,
    skills,
    company,
    degrees,
  ]);

  async function search() {
    setError("");
    setRecords(null);
    setDatasetId("");
    setState("starting");
    setMessage(STATE_LABEL.starting);
    try {
      const created = await startCapture(slug, input);
      setSessionInfo(created);
      setState("awaiting_login");
      setMessage(STATE_LABEL.awaiting_login);
    } catch (reason) {
      setState("failed");
      setError(reason instanceof Error ? reason.message : "Could not start the search.");
    }
  }

  function collect() {
    if (!sessionInfo) return;
    setError("");
    setState("collecting");
    setMessage(STATE_LABEL.collecting);
    collectCapture(sessionInfo);
  }

  function reset() {
    cancelCapture();
    setSessionInfo(null);
    setState("idle");
    setMessage("");
    setError("");
    setRecords(null);
  }

  const busy = state === "starting" || state === "collecting";
  const canCollect =
    Boolean(sessionInfo) && ["awaiting_login", "signed_in", "failed"].includes(state);

  return (
    <AppShell title="Job & talent search">
      <div className="grid gap-6 xl:grid-cols-[400px_1fr]">
        <section className="surface h-fit p-5">
          <div className="flex gap-1 rounded-md bg-slate-100 p-1">
            {([
              ["jobs", "Open jobs", Briefcase],
              ["people", "Developers & talent", Users],
            ] as const).map(([value, label, Icon]) => (
              <button
                key={value}
                onClick={() => {
                  setMode(value);
                  reset();
                }}
                className={`flex h-9 flex-1 items-center justify-center gap-2 rounded text-[13px] font-medium transition ${
                  mode === value ? "bg-white text-ink shadow-sm" : "text-slate-600"
                }`}
              >
                <Icon size={15} />
                {label}
              </button>
            ))}
          </div>

          <div className="mt-5 space-y-4">
            <Field
              label={mode === "jobs" ? "Job title or keywords" : "Role or keywords"}
              hint={
                mode === "jobs"
                  ? "For example: Backend Developer"
                  : "For example: Flutter Developer"
              }
            >
              <input
                className={inputClass}
                value={keywords}
                onChange={(event) => setKeywords(event.target.value)}
                placeholder={mode === "jobs" ? "Backend Developer" : "Flutter Developer"}
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="City">
                <input
                  className={inputClass}
                  value={city}
                  onChange={(event) => setCity(event.target.value)}
                  placeholder="Cairo"
                />
              </Field>
              <Field label="Country">
                <input
                  className={inputClass}
                  value={country}
                  onChange={(event) => setCountry(event.target.value)}
                  placeholder="Egypt"
                />
              </Field>
            </div>

            {mode === "jobs" ? (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Date posted">
                    <select
                      className={inputClass}
                      value={datePosted}
                      onChange={(event) => setDatePosted(event.target.value)}
                    >
                      {DATE_POSTED.map(([value, label]) => (
                        <option value={value} key={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Sort by">
                    <select
                      className={inputClass}
                      value={sortBy}
                      onChange={(event) => setSortBy(event.target.value)}
                    >
                      <option value="relevance">Relevance</option>
                      <option value="most_recent">Most recent</option>
                    </select>
                  </Field>
                </div>
                <Chips
                  label="Experience level"
                  options={EXPERIENCE}
                  selected={experience}
                  onChange={setExperience}
                />
                <Chips
                  label="Employment type"
                  options={EMPLOYMENT}
                  selected={employment}
                  onChange={setEmployment}
                />
                <Chips
                  label="Workplace"
                  options={WORKPLACE}
                  selected={workplace}
                  onChange={setWorkplace}
                />
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={easyApply}
                    onChange={(event) => setEasyApply(event.target.checked)}
                  />
                  Easy Apply only
                </label>
              </>
            ) : (
              <>
                <Field label="Skills" hint="One per line; added to the query.">
                  <textarea
                    className="min-h-20 w-full rounded-md border border-line p-3 text-sm outline-none focus:border-accent"
                    value={skills}
                    onChange={(event) => setSkills(event.target.value)}
                    placeholder={"Dart\nFirebase"}
                  />
                </Field>
                <Field label="Company">
                  <input
                    className={inputClass}
                    value={company}
                    onChange={(event) => setCompany(event.target.value)}
                    placeholder="Any company"
                  />
                </Field>
                <Chips
                  label="Connection degree"
                  options={DEGREES}
                  selected={degrees}
                  onChange={setDegrees}
                />
              </>
            )}

            <Field label="Maximum results">
              <input
                type="number"
                min={1}
                max={100}
                className={inputClass}
                value={limit}
                onChange={(event) => setLimit(Number(event.target.value))}
              />
            </Field>
          </div>

          <div className="mt-5 flex gap-2">
            <Button
              onClick={search}
              disabled={busy || keywords.trim().length < 2 || helperReady === false}
            >
              {state === "starting" ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <SearchIcon size={16} />
              )}
              Search
            </Button>
            {sessionInfo && (
              <Button variant="ghost" onClick={reset}>
                Reset
              </Button>
            )}
          </div>
        </section>

        <section className="min-w-0">
          {helperReady === false && (
            <div className="mb-5 rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <p className="font-medium">The Noxus Browser Helper is not installed.</p>
              <p className="mt-1 leading-6">
                It is what opens LinkedIn in a tab beside this one, inside the Chrome
                profile you are already signed in to, so &ldquo;Continue with
                Google&rdquo; is a single click. Open{" "}
                <span className="font-mono">chrome://extensions</span>, turn on
                Developer mode, choose <strong>Load unpacked</strong>, and select{" "}
                <span className="font-mono">apps/browser-extension</span>. Then reload
                this page.
              </p>
            </div>
          )}

          {(state !== "idle" || sessionInfo) && (
            <div className="surface mb-5 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="flex items-center gap-2 text-sm">
                  {busy && <Loader2 size={15} className="animate-spin text-slate-500" />}
                  {state === "completed" && (
                    <CheckCircle2 size={15} className="text-green-600" />
                  )}
                  {message || STATE_LABEL[state]}
                </p>
                {canCollect && (
                  <Button onClick={collect}>Collect visible results</Button>
                )}
              </div>
              {sessionInfo && (
                <p className="mt-3 truncate text-xs text-slate-500">
                  Searching{" "}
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
              {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
            </div>
          )}

          {records ? (
            <>
              <div className="mb-3 flex items-center justify-between">
                <p className="text-sm text-slate-600">
                  {records.length} result{records.length === 1 ? "" : "s"}
                </p>
                {datasetId && (
                  <div className="flex gap-2">
                    {(["json", "csv", "xlsx"] as const).map((format) => (
                      <Button
                        key={format}
                        variant="ghost"
                        onClick={() =>
                          download(
                            `/datasets/${datasetId}/export?format=${format}`,
                            `${mode}-search.${format}`,
                          )
                        }
                      >
                        <Download size={15} />
                        {format.toUpperCase()}
                      </Button>
                    ))}
                  </div>
                )}
              </div>
              {mode === "jobs" ? (
                <JobResults records={records} />
              ) : (
                <PeopleResults records={records} />
              )}
            </>
          ) : (
            <EmptyResults
              label={
                mode === "jobs"
                  ? "Describe the role, city, and country, then search. Results appear here."
                  : "Describe the role and where the people are, then search. Results appear here."
              }
            />
          )}
        </section>
      </div>
    </AppShell>
  );
}
