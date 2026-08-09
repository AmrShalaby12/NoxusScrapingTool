"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { api, setSession } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(form: FormData) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{
        access: string;
        refresh: string;
        organization: { id: string };
      }>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
          first_name: form.get("first_name"),
          organization_name: form.get("organization_name"),
        }),
      });
      setSession({
        access: result.access,
        refresh: result.refresh,
        organization: result.organization.id,
      });
      router.push("/dashboard");
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Registration failed",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="grid min-h-screen place-items-center bg-canvas p-5">
      <form action={submit} className="surface w-full max-w-sm p-6">
        <h1 className="text-xl font-semibold">Create workspace</h1>
        {error && (
          <p
            role="alert"
            className="mt-4 rounded bg-red-50 p-3 text-sm text-red-700"
          >
            {error}
          </p>
        )}
        <label className="mt-5 block text-sm font-medium">
          Name
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="first_name"
          />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Email
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="email"
            type="email"
            required
          />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Workspace name
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="organization_name"
            required
          />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Password
          <input
            className="mt-1 w-full rounded-md border border-line px-3 py-2"
            name="password"
            type="password"
            minLength={12}
            required
          />
        </label>
        <Button className="mt-6 w-full" disabled={busy}>
          {busy ? "Creating..." : "Create workspace"}
        </Button>
        <p className="mt-4 text-center text-sm text-slate-500">
          Already registered?{" "}
          <Link className="text-blue-700" href="/login">
            Sign in
          </Link>
        </p>
      </form>
    </main>
  );
}
