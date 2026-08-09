"use client";

import Link from "next/link";
import { Building2, ExternalLink, MapPin, Users } from "lucide-react";

export type JobRecord = {
  collection_status: string;
  job_url?: string;
  title?: string;
  company?: string;
  location?: string;
  posted?: string;
  easy_apply?: boolean;
  promoted?: boolean;
  reason?: string;
};

export type PersonRecord = {
  collection_status: string;
  profile_url?: string;
  full_name?: string;
  headline?: string;
  location?: string;
  connection_degree?: string;
  reason?: string;
};

export function AccessLimited({ reason }: { reason?: string }) {
  return (
    <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
      LinkedIn presented a sign-in wall, checkpoint, or CAPTCHA, so nothing was
      collected
      {reason ? ` (${reason})` : ""}. Noxus stops there by design. Sign in fully
      in the LinkedIn tab and search again.
    </div>
  );
}

export function JobResults({ records }: { records: JobRecord[] }) {
  const limited = records.find((item) => item.collection_status === "access_limited");
  if (limited) return <AccessLimited reason={limited.reason} />;
  return (
    <ul className="space-y-3">
      {records.map((job, index) => (
        <li className="surface p-4" key={job.job_url || index}>
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <p className="truncate font-medium">{job.title || "Untitled role"}</p>
              <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
                {job.company && (
                  <span className="flex items-center gap-1.5">
                    <Building2 size={14} />
                    {job.company}
                  </span>
                )}
                {job.location && (
                  <span className="flex items-center gap-1.5">
                    <MapPin size={14} />
                    {job.location}
                  </span>
                )}
                {job.posted && <span className="text-slate-500">{job.posted}</span>}
              </p>
              <div className="mt-2 flex gap-2">
                {job.easy_apply && (
                  <span className="rounded bg-blue-50 px-2 py-0.5 text-xs text-blue-700">
                    Easy Apply
                  </span>
                )}
                {job.promoted && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                    Promoted
                  </span>
                )}
              </div>
            </div>
            {job.job_url && (
              <Link
                href={job.job_url}
                target="_blank"
                rel="noreferrer noopener"
                className="flex shrink-0 items-center gap-1.5 text-sm font-medium text-blue-700 hover:underline"
              >
                Open <ExternalLink size={14} />
              </Link>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function PeopleResults({ records }: { records: PersonRecord[] }) {
  const limited = records.find((item) => item.collection_status === "access_limited");
  if (limited) return <AccessLimited reason={limited.reason} />;
  return (
    <ul className="grid gap-3 md:grid-cols-2">
      {records.map((person, index) => (
        <li className="surface p-4" key={person.profile_url || index}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="truncate font-medium">
                {person.full_name || "Unnamed profile"}
                {person.connection_degree && (
                  <span className="ml-2 text-xs font-normal text-slate-500">
                    {person.connection_degree}
                  </span>
                )}
              </p>
              <p className="mt-1 line-clamp-2 text-sm text-slate-600">
                {person.headline}
              </p>
              {person.location && (
                <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-500">
                  <MapPin size={14} />
                  {person.location}
                </p>
              )}
            </div>
            {person.profile_url && (
              <Link
                href={person.profile_url}
                target="_blank"
                rel="noreferrer noopener"
                className="flex shrink-0 items-center gap-1.5 text-sm font-medium text-blue-700 hover:underline"
              >
                Profile <ExternalLink size={14} />
              </Link>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function EmptyResults({ label }: { label: string }) {
  return (
    <div className="surface grid place-items-center p-12 text-center">
      <Users size={26} className="text-slate-300" />
      <p className="mt-3 text-sm text-slate-500">{label}</p>
    </div>
  );
}
