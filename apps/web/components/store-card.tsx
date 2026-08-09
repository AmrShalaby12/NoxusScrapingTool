"use client";

import Link from "next/link";
import {
  Braces,
  Briefcase,
  Building2,
  Globe,
  Star,
  UserRound,
  Users,
  Workflow,
} from "lucide-react";

export type StoreActor = {
  id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  icon: string;
  namespace: string;
  author_name: string;
  store_handle: string;
  categories: string[];
  accent_color: string;
  pricing_model: "free" | "pay_per_result" | "pay_per_run" | "monthly";
  price_cents_per_1k: number;
  maintained_by_platform: boolean;
  published_at: string | null;
  total_runs: number;
  monthly_users: number;
  recent_runs: number;
  rating_average: number | null;
  rating_count: number;
  requires_interactive_signin: boolean;
};

const ICONS: Record<string, typeof Workflow> = {
  briefcase: Briefcase,
  users: Users,
  "user-round": UserRound,
  "building-2": Building2,
  globe: Globe,
  braces: Braces,
  workflow: Workflow,
};

/** The Actor's own glyph, so the Store and the Actors list agree. */
export function ActorIcon({ name, size = 18 }: { name: string; size?: number }) {
  const Icon = ICONS[name] || Workflow;
  return <Icon size={size} />;
}

/** 146000 -> "146K", 2400 -> "2.4K". Matches how store listings read counts. */
export function compact(value: number): string {
  if (value >= 1_000_000)
    return `${(value / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1).replace(/\.0$/, "")}K`;
  return String(value);
}

export function priceLabel(actor: StoreActor): string {
  if (actor.pricing_model === "free") return "Free";
  if (actor.pricing_model === "monthly")
    return `$${(actor.price_cents_per_1k / 100).toFixed(2)}/mo`;
  const unit = actor.pricing_model === "pay_per_run" ? "run" : "1K";
  return `$${(actor.price_cents_per_1k / 100).toFixed(2)} / ${unit}`;
}

export function StoreCard({
  actor,
  badge,
}: {
  actor: StoreActor;
  badge?: boolean;
}) {
  return (
    <Link
      href={`/actors/${actor.slug}`}
      className="focus-ring surface flex min-h-[176px] flex-col p-4 transition hover:border-slate-300"
    >
      <div className="flex items-start gap-3">
        <span className="relative grid h-9 w-9 shrink-0 place-items-center rounded bg-blue-50 text-blue-700">
          <ActorIcon name={actor.icon} />
          {badge && (
            <span className="absolute -right-1.5 -top-1.5 grid h-4 w-4 place-items-center rounded-full bg-amber-400 text-white">
              <Star size={9} fill="currentColor" />
            </span>
          )}
        </span>
        <span className="min-w-0">
          <span className="block truncate font-semibold">{actor.name}</span>
          <span className="block truncate font-mono text-xs text-slate-400">
            {actor.store_handle}
          </span>
        </span>
      </div>
      <p className="mt-3 line-clamp-3 flex-1 text-sm leading-6 text-slate-600">
        {actor.description}
      </p>
      <div className="mt-4 flex items-center justify-between gap-2 border-t border-line pt-3 text-xs text-slate-500">
        <span className="flex min-w-0 items-center gap-1.5">
          <span className="grid h-4 w-4 shrink-0 place-items-center rounded-full bg-slate-200 text-[8px] font-bold text-slate-600">
            {actor.author_name.slice(0, 1).toUpperCase()}
          </span>
          <span className="truncate">{actor.author_name}</span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {actor.rating_average !== null && (
            <span className="flex items-center gap-1">
              <Star size={11} />
              {actor.rating_average.toFixed(1)}
              <span className="text-slate-400">({actor.rating_count})</span>
            </span>
          )}
          <span className="flex items-center gap-1">
            <Users size={11} />
            {compact(actor.monthly_users)}
          </span>
        </span>
      </div>
    </Link>
  );
}

export function StoreGrid({
  actors,
  badge,
  empty,
}: {
  actors: StoreActor[];
  badge?: boolean;
  empty: string;
}) {
  if (!actors.length)
    return (
      <p className="rounded-md border border-dashed border-line bg-white p-8 text-center text-sm text-slate-500">
        {empty}
      </p>
    );
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {actors.map((actor) => (
        <StoreCard actor={actor} badge={badge} key={actor.id} />
      ))}
    </div>
  );
}

export function StoreCardSkeleton() {
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 8 }).map((_, index) => (
        <div key={index} className="surface h-[176px] animate-pulse" />
      ))}
    </div>
  );
}
