"use client";

import { use } from "react";
import Link from "next/link";
import { useApi, Loading, ErrorBox, ScoreBadge, VerifyBadge, PageTitle } from "@/components/ui";
import { fmtDate } from "@/lib/api";

export default function EventDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, error, loading } = useApi<any>(`/api/events/${id}`);
  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return null;
  const { event, articles, entities, timeline, reports } = data;

  return (
    <div>
      <PageTitle title={event.title} subtitle={`${event.event_type} · first detected ${fmtDate(event.first_detected_at)}`}>
        <div className="flex gap-2">
          <ScoreBadge score={event.importance_score} />
          <VerifyBadge status={event.verification_status} />
        </div>
      </PageTitle>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <section className="card">
            <h2 className="mb-2 font-semibold">Summary</h2>
            <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-300">{event.summary || "No summary yet."}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(event.topics || []).map((t: string) => (
                <span key={t} className="badge bg-slate-100 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-400">{t}</span>
              ))}
            </div>
          </section>

          <section className="card">
            <h2 className="mb-2 font-semibold">Related coverage ({articles.length})</h2>
            <div className="space-y-3">
              {articles.map((a: any) => (
                <div key={a.id} className="border-l-2 border-slate-200 pl-3 dark:border-slate-700">
                  <div className="flex items-start justify-between gap-2">
                    <a href={a.canonical_url} target="_blank" rel="noreferrer"
                       className="text-sm font-medium hover:text-accent dark:hover:text-accent-dark">{a.title}</a>
                    <span className="badge shrink-0 bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{a.role}</span>
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-xs text-slate-500">{a.summary}</p>
                  <div className="mt-1 text-xs text-slate-500">
                    {a.source?.name} · {fmtDate(a.published_at)} · match confidence {(a.confidence * 100).toFixed(0)}%
                  </div>
                </div>
              ))}
            </div>
          </section>

          {reports.length > 0 && (
            <section className="card">
              <h2 className="mb-2 font-semibold">Research analysis</h2>
              {reports.map((r: any) => (
                <Link key={r.id} href="/research" className="block text-sm text-accent dark:text-accent-dark">
                  🔬 {r.title} ({r.generation_method})
                </Link>
              ))}
            </section>
          )}

          <section className="card">
            <h2 className="mb-2 font-semibold">Timeline</h2>
            <div className="space-y-1.5">
              {timeline.map((h: any) => (
                <div key={h.id} className="flex gap-2 text-xs">
                  <span className="w-32 shrink-0 text-slate-500">{fmtDate(h.created_at)}</span>
                  <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{h.action}</span>
                  <span className="text-slate-500">{h.actor}</span>
                </div>
              ))}
            </div>
          </section>
        </div>

        <div className="space-y-4">
          <section className="card">
            <h2 className="mb-2 font-semibold">Entities</h2>
            {entities.length === 0 && <p className="text-sm text-slate-500">None extracted</p>}
            <div className="flex flex-wrap gap-1.5">
              {entities.map((e: any) => (
                <span key={e.id} className="badge bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                      title={e.entity_type}>
                  {e.canonical_name}
                </span>
              ))}
            </div>
          </section>

          <section className="card">
            <h2 className="mb-2 font-semibold">Importance breakdown</h2>
            <div className="space-y-2">
              {Object.entries(event.importance_components?.components || {}).map(([key, c]: [string, any]) => (
                <div key={key}>
                  <div className="flex justify-between text-xs">
                    <span className="capitalize">{key.replaceAll("_", " ")}</span>
                    <span className="font-mono">{c.value}</span>
                  </div>
                  <div className="mt-0.5 h-1.5 rounded bg-slate-200 dark:bg-slate-800">
                    <div className="h-1.5 rounded bg-accent dark:bg-accent-dark" style={{ width: `${Math.min(100, c.value * 100)}%` }} />
                  </div>
                  <div className="text-[11px] text-slate-500">{c.reason}</div>
                </div>
              ))}
            </div>
          </section>

          <section className="card">
            <h2 className="mb-2 font-semibold">Suggested actions</h2>
            <ul className="list-disc space-y-1 pl-4 text-sm text-slate-600 dark:text-slate-300">
              <li>Review the primary source before acting on reported claims.</li>
              <li>{event.verification_status === "independently_confirmed"
                ? "Cross-source confirmation exists; still verify specifics."
                : "Await independent confirmation for high-stakes decisions."}</li>
              <li><Link href="/research" className="text-accent dark:text-accent-dark">Start a research job</Link> on this event.</li>
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}