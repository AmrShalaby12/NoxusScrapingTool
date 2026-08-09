"use client";
import { AppShell } from "@/components/app-shell";

export default function SettingsPage() {
  return (
    <AppShell title="Organization settings">
      <section className="surface max-w-2xl p-6">
        <h2 className="font-semibold">Security baseline</h2>
        <dl className="mt-5 divide-y divide-line text-sm">
          <div className="flex justify-between gap-4 py-3">
            <dt className="text-slate-600">Tenant data access</dt>
            <dd className="font-medium">Membership scoped</dd>
          </div>
          <div className="flex justify-between gap-4 py-3">
            <dt className="text-slate-600">API key storage</dt>
            <dd className="font-medium">One-way hash</dd>
          </div>
          <div className="flex justify-between gap-4 py-3">
            <dt className="text-slate-600">Actor isolation</dt>
            <dd className="font-medium">Non-root container</dd>
          </div>
          <div className="flex justify-between gap-4 py-3">
            <dt className="text-slate-600">Webhook signatures</dt>
            <dd className="font-medium">HMAC SHA-256</dd>
          </div>
        </dl>
      </section>
    </AppShell>
  );
}
