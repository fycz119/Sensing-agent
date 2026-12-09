"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export function useApi<T>(path: string | null, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api<T>(path)
      .then((d) => { if (!cancelled) setData(d); })
      .catch((e) => { if (!cancelled) setError(e.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);

  return { data, error, loading, setData };
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="py-8 text-center text-sm text-slate-500">{label}</div>;
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="card border-red-300 text-sm text-red-600 dark:border-red-900 dark:text-red-400">
      {message}
    </div>
  );
}

export function Empty({ label }: { label: string }) {
  return <div className="py-8 text-center text-sm text-slate-500">{label}</div>;
}

export function ScoreBadge({ score }: { score: number }) {
  const color = score >= 75 ? "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300"
    : score >= 50 ? "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
    : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400";
  return <span className={`badge ${color}`}>{score.toFixed(0)}</span>;
}

export function VerifyBadge({ status }: { status: string }) {
  const map: Record<string, [string, string]> = {
    independently_confirmed: ["✓ confirmed", "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"],
    source_reported: ["source-reported", "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300"],
    unverified: ["unverified", "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"],
  };
  const [label, cls] = map[status] || map.unverified;
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function CategoryBadge({ category }: { category: string }) {
  return <span className="badge bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">{category}</span>;
}

export function PageTitle({ title, subtitle, children }: { title: string; subtitle?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}