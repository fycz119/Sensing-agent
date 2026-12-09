"use client";

import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";

export default function OpportunitiesPage() {
  const { data, error, loading } = useApi<any[]>("/api/opportunities");

  return (
    <div>
      <PageTitle title="Opportunity Radar" subtitle="Evidence-backed hypotheses — every item is explicitly unvalidated" />
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No opportunities generated yet — analysis runs weekly on real trend and research signals" />}
      <div className="space-y-3">
        {data?.map((o) => (
          <div key={o.id} className="card">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="font-medium">{o.title}</div>
              <div className="flex gap-1.5">
                <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{o.opportunity_type}</span>
                <span className="badge bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300">{o.status}</span>
              </div>
            </div>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{o.description}</p>
            <div className="mt-3 grid gap-3 text-xs md:grid-cols-2">
              <div>
                <h3 className="font-semibold text-slate-500">Supporting signals</h3>
                <ul className="mt-1 list-disc pl-4 text-slate-600 dark:text-slate-300">
                  {o.supporting_signals?.map((s: any, i: number) => (
                    <li key={i}>{s.type}: {s.topic || s.claim || ""} {s.z_score != null && `(z=${s.z_score})`}</li>
                  ))}
                </ul>
                <h3 className="mt-2 font-semibold text-slate-500">Competitors / related entities</h3>
                <div className="mt-1 flex flex-wrap gap-1">
                  {o.competitors?.map((c: string) => (
                    <span key={c} className="badge bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">{c}</span>
                  ))}
                </div>
              </div>
              <div>
                <h3 className="font-semibold text-slate-500">Risks</h3>
                <ul className="mt-1 list-disc pl-4 text-slate-600 dark:text-slate-300">
                  {o.risks?.map((r: string, i: number) => <li key={i}>{r}</li>)}
                </ul>
                <h3 className="mt-2 font-semibold text-slate-500">Validation experiments</h3>
                <ul className="mt-1 list-disc pl-4 text-slate-600 dark:text-slate-300">
                  {o.validation_experiments?.map((v: string, i: number) => <li key={i}>{v}</li>)}
                </ul>
              </div>
            </div>
            <div className="mt-2 text-[11px] text-slate-400">
              {o.evidence_article_ids?.length || 0} evidence articles · {o.commercial_uncertainty}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}