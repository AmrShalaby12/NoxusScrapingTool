import Link from "next/link";
import { ArrowRight, ShieldCheck, Workflow } from "lucide-react";

export default function LandingPage() {
  return (
    <main className="min-h-screen bg-ink text-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <span className="flex items-center gap-2 font-semibold">
          <span className="grid h-7 w-7 place-items-center rounded bg-white text-xs text-ink">
            N
          </span>
          Noxus Scrape Cloud
        </span>
        <Link
          href="/login"
          className="rounded-md border border-white/30 px-3 py-2 text-sm hover:bg-white/10"
        >
          Sign in
        </Link>
      </header>
      <section className="mx-auto grid min-h-[72vh] max-w-6xl content-center px-6 pb-16">
        <p className="mb-5 text-sm font-medium text-blue-300">
          COMPLIANT WEB AUTOMATION
        </p>
        <h1 className="max-w-4xl text-5xl font-semibold leading-tight sm:text-6xl">
          Noxus Scrape Cloud
        </h1>
        <p className="mt-6 max-w-2xl text-lg leading-8 text-slate-300">
          Run approved data collectors in isolated containers, manage output
          datasets, and automate recurring workflows without compromising tenant
          controls.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            href="/register"
            className="inline-flex h-10 items-center gap-2 rounded-md bg-white px-4 text-sm font-medium text-ink"
          >
            Create workspace <ArrowRight size={16} />
          </Link>
          <Link
            href="/actors"
            className="inline-flex h-10 items-center rounded-md border border-white/30 px-4 text-sm hover:bg-white/10"
          >
            Browse approved Actors
          </Link>
        </div>
      </section>
      <section className="border-t border-white/15 px-6 py-8">
        <div className="mx-auto grid max-w-6xl gap-6 text-sm text-slate-300 sm:grid-cols-3">
          <p className="flex items-center gap-2">
            <ShieldCheck size={17} className="text-blue-300" />
            Tenant-scoped controls
          </p>
          <p className="flex items-center gap-2">
            <Workflow size={17} className="text-blue-300" />
            Container-isolated execution
          </p>
          <p>
            Public URLs only. No login automation, CAPTCHA solving, or
            access-control bypass.
          </p>
        </div>
      </section>
    </main>
  );
}
