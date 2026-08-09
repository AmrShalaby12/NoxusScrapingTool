"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Search } from "lucide-react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ErrorState, LoadingRows } from "@/components/page-parts";
import {
  StoreCardSkeleton,
  StoreGrid,
  type StoreActor,
} from "@/components/store-card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { api, apiPaged } from "@/lib/api";

const SORTS = [
  ["popularity", "Most used"],
  ["trending", "Trending"],
  ["rating", "Top rated"],
  ["newest", "Newest"],
  ["name", "Name"],
] as const;

const MAINTAINERS = [
  ["", "Everyone"],
  ["platform", "Noxus"],
  ["community", "Community"],
] as const;

const PAGE_SIZE = 24;
const selectClass =
  "h-9 rounded-md border border-line bg-white px-2 text-sm text-slate-700 focus-ring";

function StoreListing() {
  const router = useRouter();
  const params = useSearchParams();
  const search = params.get("search") || "";
  const category = params.get("category") || "";
  const sort = params.get("sort") || "popularity";
  const maintainer = params.get("maintainer") || "";
  const page = Math.max(1, Number(params.get("page") || 1));
  const [term, setTerm] = useState(search);

  function update(changes: Record<string, string>) {
    const next = new URLSearchParams(params.toString());
    Object.entries({ page: "1", ...changes }).forEach(([key, value]) => {
      if (value) next.set(key, value);
      else next.delete(key);
    });
    router.push(`/store/all?${next}`);
  }

  const categories = useQuery({
    queryKey: ["store-categories"],
    queryFn: () =>
      api<{ categories: { name: string; count: number }[] }>(
        "/store/home?limit=1",
      ),
  });
  const query = useQuery({
    queryKey: ["store-all", search, category, sort, maintainer, page],
    queryFn: () =>
      apiPaged<StoreActor>(
        `/store?${new URLSearchParams({
          search,
          category,
          sort,
          maintainer,
          page: String(page),
          page_size: String(PAGE_SIZE),
        })}`,
      ),
    placeholderData: keepPreviousData,
  });
  const total = query.data?.count || 0;
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <>
      <Link
        href="/store"
        className="inline-flex items-center gap-2 text-sm text-slate-500 hover:text-ink"
      >
        <ArrowLeft size={15} /> Store
      </Link>
      <header className="mt-3">
        <h2 className="text-2xl font-semibold">All Actors</h2>
        <p className="mt-1 text-sm text-slate-500">
          {query.isLoading
            ? "Loading..."
            : `${total} Actor${total === 1 ? "" : "s"}`}
        </p>
      </header>

      <form
        className="mt-5 flex max-w-md items-center gap-2 rounded-md border border-line bg-white px-3 focus-within:border-accent"
        onSubmit={(event) => {
          event.preventDefault();
          update({ search: term.trim() });
        }}
      >
        <Search size={17} className="shrink-0 text-slate-400" />
        <input
          className="h-10 w-full outline-none"
          value={term}
          onChange={(event) => setTerm(event.target.value)}
          placeholder="Search Actors"
          aria-label="Search Actors"
        />
      </form>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <select
          aria-label="Category"
          className={selectClass}
          value={category}
          onChange={(event) => update({ category: event.target.value })}
        >
          <option value="">All categories</option>
          {(categories.data?.categories || []).map((item) => (
            <option value={item.name} key={item.name}>
              {item.name} ({item.count})
            </option>
          ))}
        </select>
        <select
          aria-label="Sort by"
          className={selectClass}
          value={sort}
          onChange={(event) => update({ sort: event.target.value })}
        >
          {SORTS.map(([value, label]) => (
            <option value={value} key={value}>
              {label}
            </option>
          ))}
        </select>
        <div className="flex gap-1 rounded-md border border-line bg-white p-0.5">
          {MAINTAINERS.map(([value, label]) => (
            <button
              key={label}
              onClick={() => update({ maintainer: value })}
              className={cn(
                "focus-ring rounded px-2.5 py-1 text-[13px] transition",
                maintainer === value
                  ? "bg-blue-50 text-blue-700"
                  : "text-slate-600 hover:bg-slate-50",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-6">
        {query.isLoading ? (
          <StoreCardSkeleton />
        ) : query.error ? (
          <ErrorState message={(query.error as Error).message} />
        ) : (
          <StoreGrid
            actors={query.data?.results || []}
            empty="No Actor matches these filters."
          />
        )}
      </div>

      {lastPage > 1 && (
        <div className="mt-6 flex items-center justify-center gap-3 text-sm text-slate-600">
          <Button
            variant="secondary"
            disabled={page <= 1}
            onClick={() => update({ page: String(page - 1) })}
          >
            Previous
          </Button>
          <span>
            Page {page} of {lastPage}
          </span>
          <Button
            variant="secondary"
            disabled={page >= lastPage}
            onClick={() => update({ page: String(page + 1) })}
          >
            Next
          </Button>
        </div>
      )}
    </>
  );
}

export default function StoreAllPage() {
  return (
    <AppShell title="Store">
      <Suspense fallback={<LoadingRows />}>
        <StoreListing />
      </Suspense>
    </AppShell>
  );
}
