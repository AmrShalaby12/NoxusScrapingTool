"use client";

import { API_URL, api } from "@/lib/api";

export type CaptureKind = "profile" | "jobs" | "people";

export type CaptureSession = {
  run_id: string;
  capture_id: string;
  capture_token: string;
  capture_kind: CaptureKind;
  target_url: string;
  max_items: number;
  summary: string;
  profile_url: string;
  login_url: string;
  expires_at: string;
};

export type HelperState =
  | "idle"
  | "starting"
  | "awaiting_login"
  | "signed_in"
  | "collecting"
  | "completed"
  | "failed";

type HelperMessage = {
  source?: string;
  type?: string;
  state?: HelperState;
  message?: string;
  runId?: string;
};

function post(type: string, task?: unknown) {
  window.postMessage({ source: "noxus-dashboard", type, task }, window.location.origin);
}

/**
 * Resolves true when the local Noxus Browser Helper answers a ping. Without it
 * there is no way to drive the operator's own browser tab, so the UI falls back
 * to explaining how to install it.
 */
export function detectHelper(timeoutMs = 1200): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      window.removeEventListener("message", listener);
      resolve(false);
    }, timeoutMs);
    function listener(event: MessageEvent<HelperMessage>) {
      if (
        event.source !== window ||
        event.data?.source !== "noxus-browser-helper" ||
        event.data?.type !== "linkedin-helper-ready"
      )
        return;
      clearTimeout(timer);
      window.removeEventListener("message", listener);
      resolve(true);
    }
    window.addEventListener("message", listener);
    post("linkedin-ping");
  });
}

/** Subscribes to helper status updates; returns the unsubscribe function. */
export function onHelperStatus(
  handler: (state: HelperState, message: string) => void,
): () => void {
  function listener(event: MessageEvent<HelperMessage>) {
    if (event.source !== window || event.data?.source !== "noxus-browser-helper") return;
    const { type, state, message } = event.data;
    if (type === "linkedin-status" && state) handler(state, message || "");
    else if (type?.endsWith("-failed")) handler("failed", message || "The browser helper failed.");
  }
  window.addEventListener("message", listener);
  return () => window.removeEventListener("message", listener);
}

function taskFor(session: CaptureSession) {
  return {
    apiUrl: API_URL,
    runId: session.run_id,
    captureId: session.capture_id,
    captureToken: session.capture_token,
    captureKind: session.capture_kind,
    targetUrl: session.target_url,
    profileUrl: session.profile_url,
    maxItems: session.max_items,
    loginUrl: session.login_url,
  };
}

/** Reserves a run on the API and asks the helper to open the LinkedIn side tab. */
export async function startCapture(
  slug: string,
  input: Record<string, unknown>,
): Promise<CaptureSession> {
  const session = await api<CaptureSession>(`/actors/${slug}/browser-captures`, {
    method: "POST",
    body: JSON.stringify({ input }),
  });
  post("linkedin-start", taskFor(session));
  return session;
}

/** Asks the helper to reuse that same tab, load the results, and send them back. */
export function collectCapture(session: CaptureSession) {
  post("linkedin-complete", taskFor(session));
}

/** Completes a queue item with values an operator copied from their own tab. */
export async function completeManualCapture(
  session: CaptureSession,
  profile: Record<string, unknown>,
) {
  const response = await fetch(`${API_URL}/browser-captures/${session.capture_id}/complete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Noxus-Capture-Token": session.capture_token,
    },
    body: JSON.stringify({
      records: [
        {
          source_url: session.target_url,
          collection_status: "collected_visible_content",
          ...profile,
        },
      ],
    }),
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { message?: string };
    } | null;
    throw new Error(body?.error?.message || "Could not save this profile.");
  }
  return response.json();
}

export function cancelCapture() {
  post("linkedin-cancel");
}
