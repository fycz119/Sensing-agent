"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";

const CLASS_COLORS: Record<string, string> = {
  emerging: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  growing: "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300",
  established: "bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300",
  declining: "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  spike: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  stable: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
  insufficient_data: "bg-slate-100 text-slate-500 dark:bg-slate-800",
};

export default function TrendsPage() {
  const [cls, setCls] = useState("");
  const { data, error, loading } = useApi<any[]>(`/api/trends${cls ? `?classification=${cls}` : ""}`, [cls]);

  return (
    <div>
      <PageTitle title="Weekly Trends" subtitle="Baseline-relative topic activity — a single viral source is never a trend" />
      <div className="mb-3 flex flex-wrap gap-1.5">
        {["", "emerging", "growing", "established", "declining", "spike"].map((c) => (
          <button key={c} onClick={() => setCls(c)}
            className={`badge ${cls === c ? "bg-accent text-white dark:bg-accent-dark" : CLASS_COLORS[c] || "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"}`}>
            {c || "all"}
          </button>
        ))}
      </div>
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No trend snapshots yet — computed daily from historical baselines" />}
      <div className="grid gap-3 md:grid-cols-2">
        {data?.map((t) => (
          <div key={t.id} className="card">
            <div className="flex items-start justify-between gap-2">
              <span className="font-mono text-sm font-medium">{t.topic}</span>
              <span className={`badge ${CLASS_COLORS[t.classification] || ""}`}>{t.classification}</span>
            </div>
            <div className="mt-2 grid grid-cols-4 gap-2 text-center text-xs">
              <div><div className="text-lg font-bold">{t.article_count}</div>articles</div>
              <div><div className="text-lg font-bold">{t.event_count}</div>events</div>
              <div><div className="text-lg font-bold">{t.source_diversity}</div>sources</div>
              <div><div className="text-lg font-bold">{t.z_score?.toFixed(1)}</div>z-score</div>
            </div>
            <p className="mt-2 text-xs text-slate-500">{t.rationale?.reason}</p>
            <div className="mt-1 text-[11px] text-slate-400">
              baseline μ={t.baseline_mean?.toFixed(2)} σ={t.baseline_std?.toFixed(2)} · {t.snapshot_date}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}