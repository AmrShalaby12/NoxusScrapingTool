"use client";

import { api } from "@/lib/api";
import type { CaptureSession } from "@/lib/browser-helper";

export type ContactList = {
  id: string;
  name: string;
  description: string;
  legal_basis: string;
  retention_days: number;
  contact_count: number;
  stale_count: number;
  never_refreshed_count: number;
  created_at: string;
};

export type RefreshRun = {
  id: string;
  name: string;
  contact_list_name: string;
  status: "ready" | "running" | "paused" | "completed" | "cancelled";
  merge_policy: "newest_wins" | "fill_empty_only" | "manual_review";
  min_seconds_between_profiles: number;
  daily_limit: number;
  cursor: number;
  total_tasks: number;
  completed_tasks: number;
  updated_count: number;
  unchanged_count: number;
  skipped_count: number;
  failed_count: number;
  paused_reason: string;
  last_task_at: string | null;
  created_at: string;
};

export type ContactChange = {
  id: string;
  contact_id: string;
  profile_key: string;
  field: string;
  old_value: unknown;
  new_value: unknown;
  applied: boolean;
  reviewer: string;
  created_at: string;
};

/** What `POST /refresh-runs/<id>/next` can answer with. */
export type NextStep =
  | { status: "ready"; capture: CaptureSession; position: number; total: number }
  | { status: "waiting"; wait_seconds: number }
  | { status: "daily_limit_reached"; daily_limit: number; run: RefreshRun }
  | { status: "completed"; run: RefreshRun };

export type RefreshResult = {
  status: "updated" | "unchanged" | "access_limited";
  paused?: boolean;
  reason?: string;
  profile_key?: string;
  changed_fields?: string[];
  applied_fields?: string[];
  pending_review?: number;
  revision?: number;
  quality_score?: number;
  run_status?: RefreshRun["status"];
};

export const IMPORT_CHUNK = 500;

export type ImportRecord = {
  profile_url: string;
  external_id?: string;
  data?: Record<string, unknown>;
};

export type ImportTotals = {
  created: number;
  updated: number;
  rejected: number;
  samples: { index: number; reason: string }[];
};

/**
 * Uploads records in chunks, reporting progress as it goes. A 200,000-row file
 * is 400 requests; a failure costs one chunk, and re-sending it is safe because
 * the import upserts on the profile URL.
 */
export async function importContacts(
  listId: string,
  records: ImportRecord[],
  onProgress: (done: number, total: number) => void,
): Promise<ImportTotals> {
  const totals: ImportTotals = {
    created: 0,
    updated: 0,
    rejected: 0,
    samples: [],
  };
  for (let start = 0; start < records.length; start += IMPORT_CHUNK) {
    const chunk = records.slice(start, start + IMPORT_CHUNK);
    const result = await api<{
      created: number;
      updated: number;
      rejected_count: number;
      rejected: { index: number; reason: string }[];
    }>(`/contact-lists/${listId}/import`, {
      method: "POST",
      body: JSON.stringify({ records: chunk }),
    });
    totals.created += result.created;
    totals.updated += result.updated;
    totals.rejected += result.rejected_count;
    totals.samples.push(
      ...result.rejected
        .slice(0, 3)
        .map((item) => ({ ...item, index: item.index + start })),
    );
    onProgress(Math.min(start + IMPORT_CHUNK, records.length), records.length);
  }
  totals.samples = totals.samples.slice(0, 20);
  return totals;
}

/** Parses a CSV export into import records; expects a header row. */
export function parseCsv(text: string): ImportRecord[] {
  const rows = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (!rows.length) return [];
  const header = splitRow(rows[0]).map((name) => name.toLowerCase().trim());
  const urlIndex = header.findIndex((name) =>
    ["profile_url", "linkedin_url", "linkedin", "url", "profile"].includes(name),
  );
  if (urlIndex < 0) return [];
  const idIndex = header.findIndex((name) =>
    ["external_id", "id", "user_id"].includes(name),
  );
  return rows.slice(1).map((row) => {
    const cells = splitRow(row);
    const data: Record<string, unknown> = {};
    header.forEach((name, index) => {
      if (index === urlIndex || index === idIndex) return;
      const value = (cells[index] || "").trim();
      if (value) data[name] = value;
    });
    return {
      profile_url: (cells[urlIndex] || "").trim(),
      external_id: idIndex >= 0 ? (cells[idIndex] || "").trim() : undefined,
      data,
    };
  });
}

/** Turns a pasted, one-link-per-line list into records for the same safe import path. */
export function parseLinkedInLinks(text: string): ImportRecord[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim().replace(/^['\"]|['\"]$/g, ""))
    .filter(Boolean)
    .map((profile_url) => ({ profile_url }));
}

/** Minimal RFC-4180 row splitter: handles quoted cells and escaped quotes. */
function splitRow(row: string): string[] {
  const cells: string[] = [];
  let cell = "";
  let quoted = false;
  for (let index = 0; index < row.length; index += 1) {
    const character = row[index];
    if (quoted) {
      if (character === '"' && row[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else if (character === '"') quoted = false;
      else cell += character;
    } else if (character === '"') quoted = true;
    else if (character === ",") {
      cells.push(cell);
      cell = "";
    } else cell += character;
  }
  cells.push(cell);
  return cells;
}
