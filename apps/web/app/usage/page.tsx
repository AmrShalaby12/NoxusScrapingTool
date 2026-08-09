"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows } from "@/components/page-parts";
import { api } from "@/lib/api";

type Usage = {
  usage: Record<string, number>;
  plan?: {
    code: string;
    name: string;
    price_cents: number;
    limits: Record<string, number>;
  };
};
type Plan = {
  code: string;
  name: string;
  price_cents: number;
  limits: Record<string, number>;
};
export default function UsagePage() {
  const client = useQueryClient();
  const usage = useQuery({
    queryKey: ["usage"],
    queryFn: () => api<Usage>("/usage"),
  });
  const plans = useQuery({
    queryKey: ["plans"],
    queryFn: () => api<Plan[]>("/billing/plans"),
  });
  return (
    <AppShell title="Usage & billing">
      {usage.isLoading ? (
        <LoadingRows />
      ) : usage.error ? (
        <ErrorState message={(usage.error as Error).message} />
      ) : (
        <>
          <section className="surface p-5">
            <p className="text-sm text-slate-500">Current plan</p>
            <h2 className="mt-1 text-xl font-semibold">
              {usage.data?.plan?.name || "No plan"}
            </h2>
            <div className="mt-5 grid gap-4 sm:grid-cols-3">
              {Object.entries(usage.data?.usage || {}).map(([name, value]) => (
                <div key={name} className="border-l-2 border-blue-500 pl-3">
                  <p className="text-xs uppercase text-slate-500">
                    {name.replaceAll("_", " ")}
                  </p>
                  <p className="mt-1 text-lg font-semibold">
                    {value.toLocaleString()}
                  </p>
                </div>
              ))}
            </div>
          </section>
          <h2 className="mt-8 mb-3 font-semibold">Plans</h2>
          <div className="grid gap-4 md:grid-cols-3">
            {plans.data?.map((plan) => (
              <article key={plan.code} className="surface p-5">
                <h3 className="font-semibold">{plan.name}</h3>
                <p className="mt-2 text-2xl font-semibold">
                  ${(plan.price_cents / 100).toFixed(0)}
                  <span className="text-sm font-normal text-slate-500">
                    {" "}
                    / month
                  </span>
                </p>
                <p className="mt-4 text-sm text-slate-600">
                  {plan.limits.runs_per_month.toLocaleString()} runs / month
                </p>
                <Button
                  className="mt-5"
                  variant={
                    usage.data?.plan?.code === plan.code
                      ? "secondary"
                      : "primary"
                  }
                  onClick={async () => {
                    await api("/billing/subscription", {
                      method: "POST",
                      body: JSON.stringify({ plan_code: plan.code }),
                    });
                    client.invalidateQueries({ queryKey: ["usage"] });
                  }}
                >
                  {usage.data?.plan?.code === plan.code
                    ? "Current plan"
                    : "Select plan"}
                </Button>
              </article>
            ))}
          </div>
        </>
      )}
    </AppShell>
  );
}
