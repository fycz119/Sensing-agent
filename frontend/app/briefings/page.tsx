"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { fmtDate } from "@/lib/api";

function BriefingsInner() {
  const search = useSearchParams();
  const [selected, setSelected] = useState<string | null>(search.get("id"));
  const [kind, setKind] = useState("");
  const list = useApi<any[]>(`/api/briefings${kind ? `?kind=${kind}` : ""}`, [kind]);
  const detail = useApi<any>(selected ? `/api/briefings/${selected}` : null, [selected]);

  return (
    <div>
      <PageTitle title="Briefings" subtitle="Automated intelligence reports with recorded data cutoffs" />
      <div className="mb-3 flex flex-wrap gap-1.5">
        {[["", "All"], ["daily_global", "Daily Global"], ["daily_ai", "Daily AI"],
          ["daily_startup", "Daily Startup"], ["weekly_trends", "Weekly Trends"]].map(([k, label]) => (
          <button key={k} onClick={() => setKind(k)}
            className={`badge ${kind === k ? "bg-accent text-white dark:bg-accent-dark" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"}`}>
            {label}
          </button>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card max-h-[75vh] overflow-y-auto">
          {list.loading && <Loading />}
          {list.error && <ErrorBox message={list.error} />}
          {list.data?.length === 0 && <Empty label="No briefings yet — generated daily at 06:00 UTC" />}
          <div className="space-y-1.5">
            {list.data?.map((b) => (
              <button key={b.id} onClick={() => setSelected(b.id)}
                className={`block w-full rounded-md p-2 text-left text-sm ${selected === b.id ? "bg-accent/10 dark:bg-accent-dark/15" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
                <div className="font-medium leading-snug">{b.title}</div>
                <div className="text-xs text-slate-500">{b.kind} · {fmtDate(b.created_at)}</div>
              </button>
            ))}
          </div>
        </div>
        <div className="lg:col-span-2">
          {!selected && <Empty label="Select a briefing to read" />}
          {detail.loading && <Loading />}
          {detail.data && (
            <div className="card prose-report max-h-[75vh] overflow-y-auto">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-xs text-slate-500">Data cutoff: {fmtDate(detail.data.data_cutoff_at)} UTC</span>
                <button className="btn-ghost" onClick={() => window.print()}>Print / PDF</button>
              </div>
              <h1>{detail.data.title}</h1>
              {Object.entries(detail.data.sections).map(([name, body]: [string, any]) => (
                <div key={name}>
                  <h2>{name}</h2>
                  <div className="whitespace-pre-wrap text-sm leading-relaxed">{body}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function BriefingsPage() {
  return <Suspense fallback={<Loading />}><BriefingsInner /></Suspense>;
}