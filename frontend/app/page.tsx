"use client";

import Link from "next/link";
import { useApi, Loading, ErrorBox, Empty, ScoreBadge, VerifyBadge, CategoryBadge, PageTitle } from "@/components/ui";
import { fmtDate } from "@/lib/api";

type Dashboard = {
  important_events: any[]; ai_research: any[]; open_source: any[];
  startup_events: any[]; trending: any[]; recent_briefings: any[];
  agent_status: any[]; counts: Record<string, number>;
};

export default function DashboardPage() {
  const { data, error, loading } = useApi<Dashboard>("/api/dashboard");
  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return <Empty label="No data" />;

  return (
    <div>
      <PageTitle title="Dashboard" subtitle="Live view of the global intelligence pipeline" />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ["Articles (24h)", data.counts.articles_24h],
          ["Events (24h)", data.counts.events_24h],
          ["Active sources", data.counts.active_sources],
          ["Research running", data.counts.research_running],
        ].map(([label, value]) => (
          <div key={label as string} className="card">
            <div className="text-2xl font-bold">{value as number}</div>
            <div className="text-xs text-slate-500">{label}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card">
          <h2 className="mb-2 font-semibold">Important events</h2>
          {data.important_events.length === 0 && <Empty label="No events in the last 24h" />}
          <div className="space-y-2">
            {data.important_events.map((e) => (
              <Link key={e.id} href={`/events/${e.id}`} className="block rounded-md p-2 hover:bg-slate-100 dark:hover:bg-slate-800">
                <div className="flex items-start justify-between gap-2">
                  <span className="text-sm font-medium leading-snug">{e.title}</span>
                  <ScoreBadge score={e.importance_score} />
                </div>
                <div className="mt-1 flex gap-2 text-xs text-slate-500">
                  <CategoryBadge category={e.category} />
                  <VerifyBadge status={e.verification_status} />
                  <span>{fmtDate(e.last_updated_at)}</span>
                </div>
              </Link>
            ))}
          </div>
        </section>

        <section className="card">
          <h2 className="mb-2 font-semibold">Trending technologies</h2>
          {data.trending.length === 0 && <Empty label="No trend signals yet — snapshots compute daily" />}
          <div className="space-y-1.5">
            {data.trending.map((t) => (
              <div key={t.id} className="flex items-center justify-between text-sm">
                <span className="font-mono text-xs">{t.topic}</span>
                <span className="badge bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">
                  {t.classification} · z={t.z_score?.toFixed(1)}
                </span>
              </div>
            ))}
          </div>
          <Link href="/trends" className="mt-2 block text-xs text-accent dark:text-accent-dark">View all trends →</Link>
        </section>

        <section className="card">
          <h2 className="mb-2 font-semibold">AI research</h2>
          {data.ai_research.length === 0 && <Empty label="No papers collected yet" />}
          <div className="space-y-1.5">
            {data.ai_research.map((a) => (
              <a key={a.id} href={a.canonical_url} target="_blank" rel="noreferrer"
                 className="block text-sm hover:text-accent dark:hover:text-accent-dark">
                📄 {a.title}
                <span className="ml-2 text-xs text-slate-500">{fmtDate(a.published_at)}</span>
              </a>
            ))}
          </div>
        </section>

        <section className="card">
          <h2 className="mb-2 font-semibold">Open-source activity</h2>
          {data.open_source.length === 0 && <Empty label="No repositories collected yet" />}
          <div className="space-y-1.5">
            {data.open_source.map((a) => (
              <a key={a.id} href={a.canonical_url} target="_blank" rel="noreferrer"
                 className="block text-sm hover:text-accent dark:hover:text-accent-dark">
                ⭐ {a.title}
                {a.raw_reference?.stars != null && (
                  <span className="ml-2 text-xs text-slate-500">{a.raw_reference.stars} stars</span>
                )}
              </a>
            ))}
          </div>
        </section>

        <section className="card">
          <h2 className="mb-2 font-semibold">Startup announcements</h2>
          {data.startup_events.length === 0 && <Empty label="No business events yet" />}
          <div className="space-y-1.5">
            {data.startup_events.map((e) => (
              <Link key={e.id} href={`/events/${e.id}`} className="block text-sm hover:text-accent dark:hover:text-accent-dark">
                🚀 {e.title}
                <span className="ml-2 text-xs text-slate-500">{e.event_type}</span>
              </Link>
            ))}
          </div>
          <Link href="/startups" className="mt-2 block text-xs text-accent dark:text-accent-dark">Startup Radar →</Link>
        </section>

        <section className="card">
          <h2 className="mb-2 font-semibold">Briefings & agent status</h2>
          <div className="space-y-1.5">
            {data.recent_briefings.map((b) => (
              <Link key={b.id} href={`/briefings?id=${b.id}`} className="block text-sm hover:text-accent dark:hover:text-accent-dark">
                📰 {b.title}
              </Link>
            ))}
            {data.recent_briefings.length === 0 && <Empty label="No briefings generated yet" />}
          </div>
          <h3 className="mb-1 mt-3 text-xs font-semibold uppercase text-slate-500">Recent tasks</h3>
          <div className="space-y-1">
            {data.agent_status.slice(0, 5).map((t) => (
              <div key={t.id} className="flex justify-between text-xs text-slate-500">
                <span className="font-mono">{t.task_name}</span>
                <span className={t.status === "success" ? "text-emerald-500" : t.status === "running" ? "text-sky-500" : "text-red-500"}>
                  {t.status}
                </span>
              </div>
            ))}
            {data.agent_status.length === 0 && <div className="text-xs text-slate-500">No task runs yet</div>}
          </div>
        </section>
      </div>
    </div>
  );
}