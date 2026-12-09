"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";

const TRIGGERABLE = [
  ["sensing.collect_all", "Collect all sources"],
  ["sensing.rescore_events", "Rescore events"],
  ["sensing.compute_trends", "Compute trends"],
  ["sensing.startup_intelligence", "Startup intelligence"],
  ["sensing.opportunity_analysis", "Opportunity analysis"],
  ["sensing.discover_sources", "Discover sources"],
  ["sensing.important_event_research", "Event research"],
  ["sensing.publish_outbox", "Publish outbox"],
  ["sensing.source_health", "Source health check"],
];

export default function AdminPage() {
  const [refresh, setRefresh] = useState(0);
  const [msg, setMsg] = useState("");
  const [tab, setTab] = useState<"tasks" | "llm" | "audit" | "dead">("tasks");
  const overview = useApi<any>("/api/admin/overview", [refresh]);
  const tasks = useApi<any[]>("/api/admin/task-runs?limit=30", [refresh, tab]);
  const llm = useApi<any>(tab === "llm" ? "/api/admin/llm-usage" : null, [refresh, tab]);
  const audit = useApi<any[]>(tab === "audit" ? "/api/admin/audit-logs" : null, [refresh, tab]);
  const dead = useApi<any[]>(tab === "dead" ? "/api/admin/dead-letters" : null, [refresh, tab]);

  const trigger = async (task: string) => {
    setMsg("");
    try {
      const r = await api<any>(`/api/admin/trigger/${task}`, { method: "POST" });
      setMsg(`${task}: ${JSON.stringify(r.result)}`);
      setRefresh((x) => x + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  const replay = async (id: string) => {
    setMsg("");
    try {
      await api(`/api/admin/dead-letters/${id}/replay`, { method: "POST" });
      setRefresh((x) => x + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  if (overview.loading) return <Loading />;
  if (overview.error) return <ErrorBox message={overview.error} />;
  const o = overview.data;

  return (
    <div>
      <PageTitle title="Admin Dashboard" subtitle="Pipeline health, model usage, budgets and audit trail" />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="card"><div className="text-2xl font-bold">{o.sources.active}</div><div className="text-xs text-slate-500">Active sources</div></div>
        <div className="card"><div className="text-2xl font-bold">{o.sources.pending_candidates}</div><div className="text-xs text-slate-500">Pending candidates</div></div>
        <div className="card"><div className="text-2xl font-bold">{o.tasks_24h.success}/{o.tasks_24h.success + o.tasks_24h.failed}</div><div className="text-xs text-slate-500">Tasks OK (24h)</div></div>
        <div className="card"><div className="text-2xl font-bold">${o.llm.spent_today_usd}</div><div className="text-xs text-slate-500">LLM spend today ({o.llm.calls_today} calls)</div></div>
      </div>

      <div className="card mb-4">
        <h2 className="mb-2 font-semibold">Manual triggers</h2>
        <div className="flex flex-wrap gap-1.5">
          {TRIGGERABLE.map(([task, label]) => (
            <button key={task} className="btn-ghost text-xs" onClick={() => trigger(task)}>{label}</button>
          ))}
        </div>
        {msg && <p className="mt-2 break-all text-xs text-slate-500">{msg}</p>}
        <div className="mt-2 text-xs text-slate-500">
          Dead letters pending: {o.dead_letters} · Outbox pending: {o.outbox_pending} · Sources in ERROR: {o.sources.error}
        </div>
      </div>

      <div className="mb-3 flex gap-1.5">
        {([["tasks", "Task runs"], ["llm", "Model usage & costs"], ["dead", "Dead letters"], ["audit", "Audit log"]] as const).map(([t, label]) => (
          <button key={t} onClick={() => setTab(t)}
            className={`badge ${tab === t ? "bg-accent text-white dark:bg-accent-dark" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"}`}>
            {label}
          </button>
        ))}
      </div>

      {tab === "tasks" && (
        <div className="card overflow-x-auto">
          {tasks.loading && <Loading />}
          <table className="w-full text-xs">
            <thead><tr className="border-b border-slate-200 text-left uppercase text-slate-500 dark:border-slate-800">
              <th className="py-1.5 pr-3">Task</th><th className="py-1.5 pr-3">Status</th><th className="py-1.5 pr-3">Attempt</th>
              <th className="py-1.5 pr-3">Cutoff</th><th className="py-1.5 pr-3">Started</th><th className="py-1.5">Result / Error</th>
            </tr></thead>
            <tbody>
              {tasks.data?.map((t) => (
                <tr key={t.id} className="border-b border-slate-100 dark:border-slate-800/60">
                  <td className="py-1.5 pr-3 font-mono">{t.task_name}</td>
                  <td className={`py-1.5 pr-3 ${t.status === "success" ? "text-emerald-500" : t.status === "running" ? "text-sky-500" : "text-red-500"}`}>{t.status}</td>
                  <td className="py-1.5 pr-3">{t.attempt}</td>
                  <td className="py-1.5 pr-3 text-slate-500">{fmtDate(t.data_cutoff_at)}</td>
                  <td className="py-1.5 pr-3 text-slate-500">{fmtDate(t.created_at)}</td>
                  <td className="max-w-[300px] truncate py-1.5 text-slate-500">{JSON.stringify(t.error || t.result)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "llm" && (
        <div className="space-y-3">
          {llm.loading && <Loading />}
          <div className="card">
            <h2 className="mb-2 font-semibold">Daily costs</h2>
            {llm.data?.daily_costs?.length === 0 && <Empty label="No LLM costs recorded — rule-based fallbacks are active (no API key configured)" />}
            <table className="w-full text-xs">
              <tbody>
                {llm.data?.daily_costs?.map((c: any, i: number) => (
                  <tr key={i} className="border-b border-slate-100 dark:border-slate-800/60">
                    <td className="py-1.5">{c.usage_date}</td><td>{c.provider}</td>
                    <td>{c.total_calls} calls</td><td className="font-mono">${c.total_cost_usd}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card">
            <h2 className="mb-2 font-semibold">Recent calls</h2>
            {llm.data?.usage?.length === 0 && <Empty label="No model calls yet" />}
            <table className="w-full text-xs">
              <tbody>
                {llm.data?.usage?.slice(0, 30).map((u: any) => (
                  <tr key={u.id} className="border-b border-slate-100 dark:border-slate-800/60">
                    <td className="py-1.5">{u.purpose}</td><td>{u.model}</td>
                    <td>{u.input_tokens}/{u.output_tokens} tok</td>
                    <td className="font-mono">${u.cost_usd}</td>
                    <td className={u.status === "ok" ? "text-emerald-500" : "text-red-500"}>{u.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "dead" && (
        <div className="card">
          {dead.loading && <Loading />}
          {dead.data?.length === 0 && <Empty label="No dead letters" />}
          <div className="space-y-2">
            {dead.data?.map((d) => (
              <div key={d.id} className="flex items-center justify-between gap-2 text-xs">
                <div>
                  <span className="font-mono">{d.task_name}</span>
                  <span className="ml-2 text-slate-500">{d.attempts} attempts · {fmtDate(d.created_at)}</span>
                  <div className="text-red-500">{d.error?.message}</div>
                </div>
                {!d.replayed_at && <button className="btn-ghost" onClick={() => replay(d.id)}>Replay</button>}
                {d.replayed_at && <span className="text-emerald-500">replayed</span>}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="card overflow-x-auto">
          {audit.loading && <Loading />}
          {audit.data?.length === 0 && <Empty label="No audit entries yet" />}
          <table className="w-full text-xs">
            <tbody>
              {audit.data?.map((a) => (
                <tr key={a.id} className="border-b border-slate-100 dark:border-slate-800/60">
                  <td className="py-1.5 pr-3 text-slate-500">{fmtDate(a.created_at)}</td>
                  <td className="pr-3">{a.agent_name}</td>
                  <td className="pr-3 font-medium">{a.action}</td>
                  <td className="pr-3 text-slate-500">{a.actor}</td>
                  <td className="max-w-[260px] truncate text-slate-500">{a.target}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}