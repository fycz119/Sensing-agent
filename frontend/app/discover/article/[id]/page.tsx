"use client";

import { use } from "react";
import Link from "next/link";
import { useApi, Loading, ErrorBox, ScoreBadge, PageTitle } from "@/components/ui";
import { api, fmtDate } from "@/lib/api";
import { useState } from "react";

export default function ArticleDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, error, loading } = useApi<any>(`/api/articles/${id}`);
  const [saved, setSaved] = useState(false);
  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return null;
  const { article, source, events } = data;

  const save = async () => {
    await api("/api/saved", { method: "POST", body: JSON.stringify({ item_type: "article", item_id: id }) });
    setSaved(true);
  };

  return (
    <div>
      <PageTitle title={article.title} subtitle={`${source?.name || "Unknown source"} · ${fmtDate(article.published_at || article.collected_at)}`}>
        <div className="flex items-center gap-2">
          <ScoreBadge score={article.importance_score} />
          <button className="btn-ghost" onClick={save} disabled={saved}>{saved ? "✓ Saved" : "Save"}</button>
          <a className="btn-primary" href={article.canonical_url} target="_blank" rel="noreferrer">Open source ↗</a>
        </div>
      </PageTitle>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <h2 className="mb-2 font-semibold">Excerpt</h2>
          <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-300">{article.summary || "No excerpt available."}</p>
          {article.author && <p className="mt-3 text-xs text-slate-500">Author: {article.author}</p>}
          <div className="mt-3 flex flex-wrap gap-1.5">
            {(article.topics || []).map((t: string) => (
              <span key={t} className="badge bg-slate-100 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-400">{t}</span>
            ))}
          </div>
        </div>
        <div className="space-y-4">
          <div className="card">
            <h2 className="mb-2 font-semibold">Linked events</h2>
            {events.length === 0 && <p className="text-sm text-slate-500">Not clustered into an event (duplicate or pending)</p>}
            {events.map((e: any) => (
              <Link key={e.id} href={`/events/${e.id}`} className="block text-sm text-accent dark:text-accent-dark">{e.title}</Link>
            ))}
          </div>
          <div className="card">
            <h2 className="mb-2 font-semibold">Provenance</h2>
            <dl className="space-y-1 text-xs text-slate-500">
              <div>Kind: {article.content_kind}</div>
              <div>Language: {article.language}</div>
              <div>Classification: {article.classification_method}</div>
              <div>Source reliability: {source?.reliability_weight}</div>
              {article.duplicate_of_id && <div className="text-amber-500">Duplicate of another article</div>}
            </dl>
          </div>
        </div>
      </div>
    </div>
  );
}