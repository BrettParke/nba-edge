import type { ReactNode } from "react";

export function Card({ title, right, children, className = "" }: {
  title?: string;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`rounded-xl border border-slate-800 bg-slate-900/70 p-4 ${className}`}>
      {(title || right) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">{title}</h2>}
          {right}
        </div>
      )}
      {children}
    </div>
  );
}

export function Badge({ tone = "slate", children }: {
  tone?: "emerald" | "blue" | "amber" | "rose" | "slate";
  children: ReactNode;
}) {
  const styles: Record<string, string> = {
    emerald: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
    blue: "bg-sky-500/20 text-sky-300 border-sky-500/40",
    amber: "bg-amber-500/20 text-amber-300 border-amber-500/40",
    rose: "bg-rose-500/20 text-rose-300 border-rose-500/40",
    slate: "bg-slate-800 text-slate-300 border-slate-700",
  };
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${styles[tone]}`}>
      {children}
    </span>
  );
}

export function StatTile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="mt-1 text-xl font-bold text-slate-100">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-400">{sub}</div>}
    </div>
  );
}
