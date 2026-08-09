"use client";
import Link from "next/link";
import { Search } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ErrorState, LoadingRows } from "@/components/page-parts";
import { ActorIcon } from "@/components/store-card";
import { api } from "@/lib/api";

type Actor = {
  id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  icon: string;
  status: string;
  versions: { version: string }[];
};
export default function ActorsPage() {
  const [term, setTerm] = useState("");
  const query = useQuery({
    queryKey: ["actors"],
    queryFn: () => api<Actor[]>("/actors"),
  });
  const actors = (query.data || []).filter((actor) =>
    `${actor.name} ${actor.description} ${actor.tags.join(" ")}`
      .toLowerCase()
      .includes(term.toLowerCase()),
  );
  return (
    <AppShell title="Actors">
      <div className="mb-6 flex max-w-md items-center gap-2 rounded-md border border-line bg-white px-3">
        <Search size={17} className="text-slate-400" />
        <input
          className="h-10 w-full outline-none"
          value={term}
          onChange={(event) => setTerm(event.target.value)}
          placeholder="Search approved Actors"
        />
      </div>
      {query.isLoading ? (
        <LoadingRows />
      ) : query.error ? (
        <ErrorState message={(query.error as Error).message} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {actors.map((actor) => (
            <article
              key={actor.id}
              className="surface flex min-h-52 flex-col p-5"
            >
              <div className="flex items-start justify-between">
                <span className="grid h-9 w-9 place-items-center rounded bg-blue-50 text-blue-700">
                  <ActorIcon name={actor.icon} />
                </span>
                <span className="rounded bg-slate-100 px-2 py-1 text-xs text-slate-600">
                  {actor.versions[0]?.version || "draft"}
                </span>
              </div>
              <h2 className="mt-5 font-semibold">{actor.name}</h2>
              <p className="mt-2 flex-1 text-sm leading-6 text-slate-600">
                {actor.description}
              </p>
              <div className="mt-4 flex items-center justify-between">
                <div className="flex gap-1">
                  {actor.tags.slice(0, 2).map((tag) => (
                    <span
                      className="rounded bg-slate-100 px-2 py-1 text-xs text-slate-500"
                      key={tag}
                    >
                      {tag}
                    </span>
                  ))}
                </div>
                <Link
                  className="text-sm font-medium text-blue-700 hover:underline"
                  href={`/actors/${actor.slug}`}
                >
                  Configure
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </AppShell>
  );
}
