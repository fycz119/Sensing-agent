"use client";

import { useState } from "react";
import Link from "next/link";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";

export default function NotificationsPage() {
  const [refresh, setRefresh] = useState(0);
  const { data, error, loading } = useApi<any[]>("/api/notifications", [refresh]);
  const history = useApi<any[]>("/api/notifications/delivery-history", [refresh]);

  const markRead = async (id: string) => {
    await api(`/api/notifications/${id}/read`, { method: "POST" });
    setRefresh((r) => r + 1);
  };

  const linkFor = (n: any) =>
    n.ref_type === "event" ? `/events/${n.ref_id}` : n.ref_type === "briefing" ? `/briefings?id=${n.ref_id}` : null;

  return (
    <div>
      <PageTitle title="Notifications" subtitle="In-app alerts and email delivery history" />
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No notifications yet" />}
      <div className="space-y-2">
        {data?.map((n) => (
          <div key={n.id} className={`card ${!n.read_at ? "border-accent/40 dark:border-accent-dark/40" : ""}`}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  {!n.read_at && <span className="h-2 w-2 rounded-full bg-accent dark:bg-accent-dark" />}
                  <span className="font-medium text-sm">{n.title}</span>
                  <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{n.kind}</span>
                </div>
                <p className="mt-1 line-clamp-2 text-xs text-slate-500">{n.body}</p>
                <div className="mt-1 text-xs text-slate-400">{fmtDate(n.created_at)}</div>
              </div>
              <div className="flex shrink-0 gap-1.5">
                {linkFor(n) && <Link className="btn-ghost px-2 py-0.5 text-xs" href={linkFor(n)!}>Open</Link>}
                {!n.read_at && <button className="btn-ghost px-2 py-0.5 text-xs" onClick={() => markRead(n.id)}>Mark read</button>}
              </div>
            </div>
          </div>
        ))}
      </div>

      <h2 className="mb-2 mt-6 font-semibold">Email delivery history</h2>
      {history.data?.length === 0 && <Empty label="No email attempts — enable email in Settings" />}
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-slate-200 text-left uppercase text-slate-500 dark:border-slate-800">
              <th className="py-1.5 pr-3">Notification</th>
              <th className="py-1.5 pr-3">Channel</th>
              <th className="py-1.5 pr-3">Attempt</th>
              <th className="py-1.5 pr-3">Status</th>
              <th className="py-1.5 pr-3">Error</th>
              <th className="py-1.5">Time</th>
            </tr>
          </thead>
          <tbody>
            {history.data?.map((a) => (
              <tr key={a.id} className="border-b border-slate-100 dark:border-slate-800/60">
                <td className="py-1.5 pr-3">{a.notification_title}</td>
                <td className="py-1.5 pr-3">{a.channel}</td>
                <td className="py-1.5 pr-3">{a.attempt}</td>
                <td className={`py-1.5 pr-3 ${a.status === "sent" ? "text-emerald-500" : a.status === "failed" ? "text-red-500" : "text-slate-500"}`}>{a.status}</td>
                <td className="py-1.5 pr-3 text-slate-500">{a.error || "—"}</td>
                <td className="py-1.5 text-slate-500">{fmtDate(a.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}