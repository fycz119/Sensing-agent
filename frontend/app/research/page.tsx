"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";

const STEP_LABELS: Record<string, string> = {
  define_question: "Define question", plan: "Plan", gather_internal: "Gather corpus",
  identify_primary: "Identify primary sources", gather_evidence: "Collect evidence",
  find_contradictions: "Find contradictions", extract_claims: "Extract claims",
  link_evidence: "Link evidence", analyze: "Analyze", generate_report: "Generate report",
  validate_references: "Validate references", done: "Done",
};

const CLAIM_COLORS: Record<string, string> = {
  original_claim: "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  source_reported: "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300",
  independent: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  contradictory: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  sensing_analysis: "bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300",
  unverified_hypothesis: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
};

export default function ResearchPage() {
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState("quick");
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [refresh, setRefresh] = useState(0);

  const jobs = useApi<any[]>("/api/research/jobs", [refresh]);
  const detail = useApi<any>(selected ? `/api/research/jobs/${selected}` : null, [refresh]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg("");
    try {
      const job = await api<any>("/api/research/jobs", {
        method: "POST", body: JSON.stringify({ question, mode }),
      });
      setQuestion("");
      await api(`/api/research/jobs/${job.id}/run`, { method: "POST" });
      setSelected(job.id);
      setRefresh((r) => r + 1);
    } catch (err: any) {
      setMsg(err.message);
    } finally {
      setBusy(false);
    }
  };

  const rerun = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      await api(`/api/research/jobs/${selected}/run`, { method: "POST" });
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
    finally { setBusy(false); }
  };

  return (
    <div>
      <PageTitle title="Research Workspace" subtitle="Evidence-backed investigations with resumable execution" />
      <form onSubmit={submit} className="card mb-4 flex flex-wrap gap-2">
        <input className="input min-w-[240px] flex-1" placeholder="Ask a research question…" required minLength={5}
               value={question} onChange={(e) => setQuestion(e.target.value)} />
        <select className="input max-w-[150px]" value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="quick">Quick</option>
          <option value="deep">Deep</option>
        </select>
        <button className="btn-primary" disabled={busy}>{busy ? "Researching…" : "Start research"}</button>
        {msg && <p className="w-full text-sm text-red-500">{msg}</p>}
      </form>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card max-h-[75vh] overflow-y-auto">
          <h2 className="mb-2 font-semibold">Jobs</h2>
          {jobs.loading && <Loading />}
          {jobs.data?.length === 0 && <Empty label="No research jobs yet" />}
          <div className="space-y-1.5">
            {jobs.data?.map((j) => (
              <button key={j.id} onClick={() => setSelected(j.id)}
                className={`block w-full rounded-md p-2 text-left text-sm ${selected === j.id ? "bg-accent/10 dark:bg-accent-dark/15" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>
                <div className="line-clamp-2 font-medium">{j.question}</div>
                <div className="mt-0.5 flex gap-2 text-xs text-slate-500">
                  <span>{j.mode}</span>
                  <span className={j.status === "completed" ? "text-emerald-500" : j.status === "failed" ? "text-red-500" : "text-sky-500"}>
                    {j.status}
                  </span>
                  <span>${j.spent_usd?.toFixed(4)}</span>
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-2">
          {!selected && <Empty label="Select or start a research job" />}
          {detail.loading && <Loading label="Loading investigation…" />}
          {detail.error && <ErrorBox message={detail.error} />}
          {detail.data && (
            <>
              <div className="card">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-semibold">{detail.data.job.question}</h2>
                  <div className="flex gap-2">
                    {detail.data.job.status === "failed" && (
                      <button className="btn-ghost" onClick={rerun} disabled={busy}>Resume</button>
                    )}
                    {detail.data.report && (
                      <a className="btn-ghost" href={`${process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000"}/api/research/jobs/${selected}/report.md`}
                         onClick={async (e) => {
                           e.preventDefault();
                           const md = await api<string>(`/api/research/jobs/${selected}/report.md`);
                           const blob = new Blob([md], { type: "text/markdown" });
                           const a = document.createElement("a");
                           a.href = URL.createObjectURL(blob);
                           a.download = `report-${selected}.md`;
                           a.click();
                         }}>Export .md</a>
                    )}
                    {detail.data.report && (
                      <button className="btn-ghost" onClick={() => window.print()}>Print / PDF</button>
                    )}
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  {Object.entries(STEP_LABELS).map(([step, label]) => {
                    const run = detail.data.steps.find((s: any) => s.step === step && s.status === "completed");
                    const failed = detail.data.steps.find((s: any) => s.step === step && s.status === "failed");
                    const cls = run ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                      : failed ? "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300"
                      : "bg-slate-100 text-slate-500 dark:bg-slate-800";
                    return <span key={step} className={`badge ${cls}`} title={step}>{label}</span>;
                  })}
                </div>
                {detail.data.job.error && (
                  <p className="mt-2 text-sm text-red-500">
                    Failed at {detail.data.job.current_step}: {detail.data.job.error.message}
                  </p>
                )}
              </div>

              {detail.data.report && (
                <div className="card prose-report max-h-[60vh] overflow-y-auto">
                  <div className="mb-2 text-xs text-slate-500">
                    Generation: {detail.data.report.generation_method} ·
                    References validated: {detail.data.report.validation?.valid_count ?? 0} ·
                    {detail.data.report.validation?.all_references_resolve ? " all references resolve ✓" : " some references removed ✗"}
                  </div>
                  {Object.entries(detail.data.report.sections).map(([name, body]: [string, any]) => (
                    <div key={name}>
                      <h2>{name.replaceAll("_", " ")}</h2>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed">{body}</div>
                    </div>
                  ))}
                </div>
              )}

              <div className="card">
                <h2 className="mb-2 font-semibold">Claims & evidence ({detail.data.claims.length})</h2>
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {detail.data.claims.map((c: any) => (
                    <div key={c.claim.id} className="text-sm">
                      <span className={`badge mr-2 ${CLAIM_COLORS[c.claim.claim_type] || ""}`}>{c.claim.claim_type}</span>
                      {c.claim.text}
                      <span className="ml-1 text-xs text-slate-500">({c.evidence_ids.length} evidence)</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="card">
                <h2 className="mb-2 font-semibold">Evidence ({detail.data.evidence.length})</h2>
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {detail.data.evidence.map((e: any) => (
                    <div key={e.id} className="border-l-2 border-slate-200 pl-2 text-xs dark:border-slate-700">
                      <a href={e.url} target="_blank" rel="noreferrer" className="font-medium text-accent dark:text-accent-dark">{e.title}</a>
                      <div className="text-slate-500">{e.independence} · {e.evidence_type} · reliability {e.reliability}</div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}