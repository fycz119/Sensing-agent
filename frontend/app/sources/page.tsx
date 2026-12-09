"use client";

import { useState } from "react";
import Link from "next/link";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api, fmtDate, getRole } from "@/lib/api";

const STATE_COLORS: Record<string, string> = {
  ACTIVE: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  APPROVED: "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300",
  PENDING_REVIEW: "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  PAUSED: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
  REJECTED: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  ERROR: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
  DISABLED: "bg-slate-100 text-slate-500 dark:bg-slate-800",
};

export default function SourcesPage() {
  const [state, setState] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [msg, setMsg] = useState("");
  const { data, error, loading } = useApi<any[]>(`/api/sources${state ? `?state=${state}` : ""}`, [state, refresh]);
  const isAdmin = getRole() === "admin";

  const act = async (id: string, newState: string) => {
    setMsg("");
    try {
      await api(`/api/sources/${id}/state`, { method: "POST", body: JSON.stringify({ state: newState }) });
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  const collect = async (id: string) => {
    setMsg("");
    try {
      await api(`/api/sources/${id}/collect`, { method: "POST" });
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  return (
    <div>
      <PageTitle title="Source Management" subtitle="Only approved, active sources are monitored">
        {isAdmin && <Link href="/sources/approval" className="btn-primary">Review candidates</Link>}
      </PageTitle>
      <div className="mb-3 flex flex-wrap gap-1.5">
        {["", "ACTIVE", "APPROVED", "PAUSED", "ERROR", "DISABLED"].map((s) => (
          <button key={s} onClick={() => setState(s)}
            className={`badge ${state === s ? "bg-accent text-white dark:bg-accent-dark" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"}`}>
            {s || "ALL"}
          </button>
        ))}
      </div>
      {msg && <ErrorBox message={msg} />}
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No sources in this state" />}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs uppercase text-slate-500 dark:border-slate-800">
              <th className="py-2 pr-3">Source</th>
              <th className="py-2 pr-3">Type</th>
              <th className="py-2 pr-3">State</th>
              <th className="py-2 pr-3">Health</th>
              <th className="py-2 pr-3">Last success</th>
              <th className="py-2 pr-3">Fails</th>
              <th className="py-2 pr-3">Interval</th>
              {isAdmin && <th className="py-2">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {data?.map((s) => (
              <tr key={s.id} className="border-b border-slate-100 dark:border-slate-800/60">
                <td className="py-2 pr-3">
                  <div className="font-medium">{s.name}</div>
                  <div className="text-xs text-slate-500">{s.domain} · {s.category}</div>
                </td>
                <td className="py-2 pr-3 font-mono text-xs">{s.adapter_type}</td>
                <td className="py-2 pr-3"><span className={`badge ${STATE_COLORS[s.state] || ""}`}>{s.state}</span></td>
                <td className="py-2 pr-3 text-xs">{s.health_status}</td>
                <td className="py-2 pr-3 text-xs text-slate-500">{fmtDate(s.last_success_at)}</td>
                <td className="py-2 pr-3 text-xs">{s.failure_count}</td>
                <td className="py-2 pr-3 text-xs">{s.collection_interval_minutes}m</td>
                {isAdmin && (
                  <td className="py-2">
                    <div className="flex gap-1">
                      {s.state === "ACTIVE" && <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => act(s.id, "PAUSED")}>Pause</button>}
                      {(s.state === "PAUSED" || s.state === "ERROR") && <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => act(s.id, "ACTIVE")}>Resume</button>}
                      {s.state === "APPROVED" && <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => act(s.id, "ACTIVE")}>Activate</button>}
                      {(s.state === "ACTIVE" || s.state === "APPROVED") && <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => collect(s.id)}>Collect now</button>}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}