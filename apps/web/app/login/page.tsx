"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { api, setSession } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(form: FormData) {
    setBusy(true);
    setError("");
    try {
      const tokens = await api<{ access: string; refresh: string }>(
        "/auth/login",
        {
          method: "POST",
          body: JSON.stringify({
            email: form.get("email"),
            password: form.get("password"),
          }),
        },
      );
      setSession(tokens);
      const me = await api<{ organizations: { id: string }[] }>("/me");
      setSession({ ...tokens, organization: me.organizations[0]?.id });
      router.push("/dashboard");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-5">
      <form action={submit} className="surface w-full max-w-sm p-6">
        <h1 className="text-xl font-semibold">Sign in</h1>
        <p className="mt-1 text-sm text-slate-500">
          Access your Noxus workspace.
        </p>
        {error && (
          <p
            role="alert"
            className="mt-4 rounded bg-red-50 p-3 text-sm text-red-700"
          >
            {error}
          </p>
        )}
        <label className="mt-5 block text-sm font-medium">
          Email
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="email"
            type="email"
            required
          />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Password
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="password"
            type="password"
            required
          />
        </label>
        <Button className="mt-6 w-full" disabled={busy}>
          {busy ? "Signing in..." : "Sign in"}
        </Button>
        <p className="mt-4 text-center text-sm text-slate-500">
          New here?{" "}
          <Link className="text-blue-700" href="/register">
            Create a workspace
          </Link>
        </p>
      </form>
    </main>
  );
}
