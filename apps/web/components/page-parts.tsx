import { AlertCircle, Inbox } from "lucide-react";
import { cn } from "@/lib/utils";

export function StatusBadge({ value }: { value: string }) {
  const tone =
    value === "succeeded"
      ? "bg-emerald-50 text-emerald-700"
      : value === "failed" || value === "timed_out"
        ? "bg-red-50 text-red-700"
        : value === "running"
          ? "bg-blue-50 text-blue-700"
          : value === "aborted"
            ? "bg-slate-100 text-slate-600"
            : "bg-amber-50 text-amber-700";
  return (
    <span
      className={cn("inline-flex rounded px-2 py-1 text-xs font-medium", tone)}
    >
      {value.replaceAll("_", " ")}
    </span>
  );
}

export function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="surface grid min-h-56 place-items-center p-6 text-center">
      <div>
        <Inbox className="mx-auto mb-3 text-slate-400" size={28} />
        <h2 className="font-medium">{title}</h2>
        <p className="mt-1 max-w-sm text-sm text-slate-500">{body}</p>
      </div>
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="flex gap-2 rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800"
    >
      <AlertCircle size={18} />
      {message}
    </div>
  );
}

export function LoadingRows() {
  return (
    <div className="surface animate-pulse divide-y divide-line">
      {Array.from({ length: 5 }).map((_, index) => (
        <div className="h-14" key={index} />
      ))}
    </div>
  );
}
