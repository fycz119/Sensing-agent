"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";

export default function ApprovalPage() {
  const [refresh, setRefresh] = useState(0);
  const [msg, setMsg] = useState("");
  const { data, error, loading } = useApi<any[]>("/api/sources/candidates", [refresh]);

  const approve = async (id: string) => {
    setMsg("");
    try {
      await api(`/api/sources/candidates/${id}/approve`, { method: "POST", body: "{}" });
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  const reject = async (id: string) => {
    setMsg("");
    try {
      await api(`/api/sources/candidates/${id}/reject`, { method: "POST", body: JSON.stringify({ reason: "Rejected via admin UI" }) });
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  return (
    <div>
      <PageTitle title="Source Approval" subtitle="Agent-discovered candidates — nothing activates without your approval" />
      {msg && <ErrorBox message={msg} />}
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No pending candidates. The discovery agent proposes new sources daily." />}
      <div className="space-y-3">
        {data?.map((c) => (
          <div key={c.id} className="card">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="font-medium">{c.name}</div>
                <a href={c.url} target="_blank" rel="noreferrer" className="text-xs text-accent dark:text-accent-dark">{c.url}</a>
              </div>
              <div className="flex gap-2">
                <button className="btn-primary" onClick={() => approve(c.id)}>Approve</button>
                <button className="btn-ghost text-red-500" onClick={() => reject(c.id)}>Reject</button>
              </div>
            </div>
            <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs text-slate-500 md:grid-cols-2">
              <div><b>Domain:</b> {c.domain}</div>
              <div><b>Category:</b> {c.category} · <b>Language:</b> {c.language}</div>
              <div><b>Method:</b> {c.proposed_method} · every {c.estimated_interval_minutes}m</div>
              <div><b>Verified:</b> {fmtDate(c.last_verified_at)}</div>
              <div className="md:col-span-2"><b>Discovery reason:</b> {c.discovery_reason}</div>
              <div className="md:col-span-2"><b>Terms:</b> {c.terms_info}</div>
              <div className="md:col-span-2"><b>Quality:</b> {JSON.stringify(c.quality_assessment)}</div>
            </dl>
          </div>
        ))}
      </div>
    </div>
  );
}