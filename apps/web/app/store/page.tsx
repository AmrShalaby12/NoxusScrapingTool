"use client";

import Link from "next/link";
import { ArrowRight, Search } from "lucide-react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ErrorState } from "@/components/page-parts";
import {
  StoreCardSkeleton,
  StoreGrid,
  type StoreActor,
} from "@/components/store-card";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";

type StoreHome = {
  categories: { name: string; count: number }[];
  total: number;
  all: StoreActor[];
  rising_stars: StoreActor[];
  community: StoreActor[];
};

function Section({
  title,
  href,
  children,
}: {
  title: string;
  href: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-10 first:mt-0">
      <div className="mb-4 flex items-end justify-between">
        <h2 className="text-base font-semibold">{title}</h2>
        <Link
          href={href}
          className="flex items-center gap-1.5 text-sm font-medium text-blue-700 hover:underline"
        >
          View all <ArrowRight size={15} />
        </Link>
      </div>
      {children}
    </section>
  );
}

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "focus-ring rounded-md border px-3 py-1.5 text-[13px] transition",
        active
          ? "border-accent bg-blue-50 text-blue-700"
          : "border-line bg-white text-slate-600 hover:border-slate-300",
      )}
    >
      {children}
    </button>
  );
}

export default function StorePage() {
  const [term, setTerm] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [showAllCategories, setShowAllCategories] = useState(false);

  const query = useQuery({
    queryKey: ["store-home", search, category],
    queryFn: () =>
      api<StoreHome>(
        `/store/home?${new URLSearchParams({ search, category, limit: "8" })}`,
      ),
    placeholderData: keepPreviousData,
  });
  const data = query.data;
  const categories = data?.categories || [];
  const visibleCategories = showAllCategories
    ? categories
    : categories.slice(0, 6);
  const listHref = (extra: Record<string, string>) =>
    `/store/all?${new URLSearchParams({ search, category, ...extra })}`;

  return (
    <AppShell title="Store">
      <header>
        <h2 className="text-2xl font-semibold">Noxus Store</h2>
        <p className="mt-1 text-sm text-slate-500">
          Approved Actors you can run, schedule, and call from the API.
        </p>
      </header>

      <form
        className="mt-5 flex max-w-md items-center gap-2 rounded-md border border-line bg-white px-3 focus-within:border-accent"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(term.trim());
        }}
      >
        <Search size={17} className="shrink-0 text-slate-400" />
        <input
          className="h-10 w-full outline-none"
          value={term}
          onChange={(event) => setTerm(event.target.value)}
          placeholder="Search Actors, publishers, or what they collect"
          aria-label="Search Actors"
        />
        <button
          type="submit"
          aria-label="Search"
          className="focus-ring grid h-7 w-7 shrink-0 place-items-center rounded border border-line text-slate-500 hover:bg-slate-50"
        >
          <ArrowRight size={14} />
        </button>
      </form>

      <div className="mt-4 flex flex-wrap gap-2">
        <Chip active={category === ""} onClick={() => setCategory("")}>
          All
        </Chip>
        {visibleCategories.map((item) => (
          <Chip
            key={item.name}
            active={category === item.name}
            onClick={() => setCategory(category === item.name ? "" : item.name)}
          >
            {item.name}
            <span className="ml-1.5 text-slate-400">{item.count}</span>
          </Chip>
        ))}
        {categories.length > 6 && (
          <Chip
            active={false}
            onClick={() => setShowAllCategories(!showAllCategories)}
          >
            {showAllCategories ? "Show less" : "..."}
          </Chip>
        )}
      </div>

      <div className="mt-8">
        {query.isLoading ? (
          <StoreCardSkeleton />
        ) : query.error ? (
          <ErrorState message={(query.error as Error).message} />
        ) : (
          <>
            <Section title="All Actors" href={listHref({})}>
              <StoreGrid
                actors={data?.all || []}
                empty="No Actor matches this search yet."
              />
            </Section>

            <Section title="Rising stars" href={listHref({ sort: "trending" })}>
              <StoreGrid
                actors={data?.rising_stars || []}
                badge
                empty="Newly published Actors appear here as they pick up runs."
              />
            </Section>

            <section className="surface mt-10 p-6 lg:p-8">
              <div className="grid items-center gap-6 lg:grid-cols-[1fr_auto]">
                <div>
                  <h2 className="text-xl font-semibold">
                    Find the people behind the jobs
                  </h2>
                  <p className="mt-2 max-w-xl text-sm leading-6 text-slate-600">
                    Search open roles by title, city, and country, then find the
                    developers who match them. Everything runs in your own
                    browser tab, on your own signed-in session.
                  </p>
                  <Link
                    href="/search"
                    className="focus-ring mt-5 inline-flex h-9 items-center gap-2 rounded-md bg-ink px-3 text-sm font-medium text-white transition-colors hover:bg-black"
                  >
                    Open job &amp; talent search
                    <ArrowRight size={15} />
                  </Link>
                </div>
                <svg
                  viewBox="0 0 260 130"
                  className="hidden h-28 w-64 lg:block"
                  aria-hidden
                >
                  <g fill="none" stroke="#1769ff" strokeWidth="1.2">
                    <path d="M20 110 L75 25 L128 62 Z" />
                    <path d="M20 110 L128 62" />
                    <path d="M145 40 L240 20 L208 112 Z" />
                    <path d="M145 40 L208 112" />
                    <path d="M240 20 L170 78" />
                  </g>
                </svg>
              </div>
            </section>

            <Section
              title="Popular Actors from the community"
              href={listHref({ maintainer: "community" })}
            >
              <StoreGrid
                actors={data?.community || []}
                empty="No community Actor has been published to this workspace yet."
              />
            </Section>
          </>
        )}
      </div>
    </AppShell>
  );
}
