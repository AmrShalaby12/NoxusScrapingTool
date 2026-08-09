export type Session = {
  access: string;
  refresh: string;
  organization?: string;
};
export const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";

function isAuthenticationPath(path: string) {
  return path.startsWith("/auth/");
}

export function session(): Session | null {
  if (typeof window === "undefined") return null;
  const value = window.localStorage.getItem("noxus_session");
  return value ? (JSON.parse(value) as Session) : null;
}

export function setSession(value: Session | null) {
  if (!value) window.localStorage.removeItem("noxus_session");
  else window.localStorage.setItem("noxus_session", JSON.stringify(value));
}

async function request<T>(
  path: string,
  init: RequestInit,
  unwrap: boolean,
): Promise<T> {
  const current = session();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  // Login and registration must not inherit an expired Authorization header.
  if (!isAuthenticationPath(path) && current?.access)
    headers.set("Authorization", `Bearer ${current.access}`);
  if (!isAuthenticationPath(path) && current?.organization)
    headers.set("X-Organization-ID", current.organization);
  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (response.status === 401 && !isAuthenticationPath(path) && current?.refresh) {
    const refresh = await fetch(`${API_URL}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: current.refresh }),
    });
    if (refresh.ok) {
      const token = (await refresh.json()) as {
        access: string;
        refresh?: string;
      };
      setSession({
        ...current,
        access: token.access,
        refresh: token.refresh || current.refresh,
      });
      return request<T>(path, init, unwrap);
    }
  }
  if (response.status === 401 && !isAuthenticationPath(path)) {
    setSession(null);
    throw new Error("Your session has expired. Please sign in again.");
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { message?: string };
    } | null;
    throw new Error(
      body?.error?.message || `Request failed (${response.status})`,
    );
  }
  if (response.status === 204) return undefined as T;
  const payload = (await response.json()) as T | { results?: T };
  return (
    unwrap &&
    typeof payload === "object" &&
    payload !== null &&
    "results" in payload
      ? payload.results
      : payload
  ) as T;
}

export function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  return request<T>(path, init, true);
}

export type Page<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

/** Like `api`, but keeps the pagination envelope instead of unwrapping it. */
export async function apiPaged<T>(path: string): Promise<Page<T>> {
  const payload = await request<Page<T> | T[]>(path, {}, false);
  return Array.isArray(payload)
    ? { count: payload.length, next: null, previous: null, results: payload }
    : payload;
}

export async function download(path: string, filename: string) {
  const current = session();
  const headers: HeadersInit = {};
  if (current?.access) headers.Authorization = `Bearer ${current.access}`;
  if (current?.organization)
    headers["X-Organization-ID"] = current.organization;
  const response = await fetch(`${API_URL}${path}`, { headers });
  if (!response.ok) throw new Error("Export failed");
  const href = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(href);
}
