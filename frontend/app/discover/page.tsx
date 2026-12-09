"use client";

import Link from "next/link";
import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, ScoreBadge, VerifyBadge, CategoryBadge, PageTitle } from "@/components/ui";
import { fmtDate } from "@/lib/api";

const CATEGORIES = ["", "ai", "research", "software", "emerging", "business", "technology"];

export default function DiscoverPage() {
  const [view, setView] = useState<"events" | "articles">("events");
  const [category, setCategory] = useState("");
  const [q, setQ] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [kind, setKind] = useState("");
  const [days, setDays] = useState(0);

  const since = days ? new Date(Date.now() - days * 86400000).toISOString() : "";
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (q) params.set("q", q);
  if (minScore) params.set("min_importance", String(minScore));
  if (view === "articles" && kind) params.set("content_kind", kind);
  if (view === "articles" && since) params.set("since", since);
  const path = `/api/${view}?${params.toString()}`;

  const { data, error, loading } = useApi<any[]>(path, [view, category, q, minScore, kind, days]);

  return (
    <div>
      <PageTitle title="Global Discover" subtitle="Filter the world's technology signal" />
      <div className="card mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-md border border-slate-300 dark:border-slate-700">
          {(["events", "articles"] as const).map((v) => (
            <button key={v} onClick={() => setView(v)}
              className={`px-3 py-1.5 text-sm capitalize ${view === v ? "bg-accent text-white dark:bg-accent-dark" : ""}`}>
              {v}
            </button>
          ))}
        </div>
        <input className="input max-w-xs" placeholder="Search…" value={q}
               onChange={(e) => setQ(e.target.value)} />
        <select className="input max-w-[140px]" value={category} onChange={(e) => setCategory(e.target.value)}>
          {CATEGORIES.map((c) => <option key={c} value={c}>{c || "All categories"}</option>)}
        </select>
        {view === "articles" && (
          <>
            <select className="input max-w-[130px]" value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">All kinds</option>
              <option value="paper">Papers</option>
              <option value="repo">Repos</option>
              <option value="article">Articles</option>
              <option value="discussion">Discussions</option>
            </select>
            <select className="input max-w-[120px]" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={0}>Any time</option>
              <option value={1}>24 hours</option>
              <option value={7}>7 days</option>
              <option value={30}>30 days</option>
            </select>
          </>
        )}
        <label className="flex items-center gap-2 text-sm text-slate-500">
          Min score
          <input type="range" min={0} max={90} step={10} value={minScore}
                 onChange={(e) => setMinScore(Number(e.target.value))} />
          <span className="w-6">{minScore}</span>
        </label>
      </div>

      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data && data.length === 0 && <Empty label="Nothing matches these filters" />}
      <div className="space-y-2">
        {data?.map((item) => (
          <div key={item.id} className="card">
            {view === "events" ? (
              <Link href={`/events/${item.id}`} className="block">
                <div className="flex items-start justify-between gap-2">
                  <span className="font-medium leading-snug">{item.title}</span>
                  <ScoreBadge score={item.importance_score} />
                </div>
                <p className="mt-1 line-clamp-2 text-sm text-slate-500">{item.summary}</p>
                <div className="mt-2 flex flex-wrap gap-2 text-xs">
                  <CategoryBadge category={item.category} />
                  <VerifyBadge status={item.verification_status} />
                  <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{item.event_type}</span>
                  <span className="text-slate-500">{fmtDate(item.last_updated_at)}</span>
                </div>
              </Link>
            ) : (
              <div>
                <div className="flex items-start justify-between gap-2">
                  <a href={item.canonical_url} target="_blank" rel="noreferrer"
                     className="font-medium leading-snug hover:text-accent dark:hover:text-accent-dark">
                    {item.title}
                  </a>
                  <ScoreBadge score={item.importance_score} />
                </div>
                <p className="mt-1 line-clamp-2 text-sm text-slate-500">{item.summary}</p>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                  <CategoryBadge category={item.category} />
                  <span className="badge bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400">{item.content_kind}</span>
                  {(item.topics || []).slice(0, 2).map((t: string) => (
                    <span key={t} className="font-mono text-[11px] text-slate-500">{t}</span>
                  ))}
                  <span className="text-slate-500">{fmtDate(item.published_at || item.collected_at)}</span>
                  <Link href={`/discover/article/${item.id}`} className="text-accent dark:text-accent-dark">details →</Link>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}