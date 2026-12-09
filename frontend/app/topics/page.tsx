"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { api } from "@/lib/api";

export default function TopicsPage() {
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [keywords, setKeywords] = useState("");
  const [desc, setDesc] = useState("");
  const [msg, setMsg] = useState("");
  const [refresh, setRefresh] = useState(0);
  const { data, error, loading } = useApi<any[]>("/api/topics", [refresh]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await api("/api/topics", {
        method: "POST",
        body: JSON.stringify({
          name, taxonomy_path: path, description: desc,
          keywords: keywords.split(",").map((k) => k.trim()).filter(Boolean),
        }),
      });
      setName(""); setPath(""); setKeywords(""); setDesc("");
      setRefresh((r) => r + 1);
    } catch (err: any) { setMsg(err.message); }
  };

  const remove = async (id: string) => {
    await api(`/api/topics/${id}`, { method: "DELETE" });
    setRefresh((r) => r + 1);
  };

  return (
    <div>
      <PageTitle title="Topic Management" subtitle="Custom monitoring topics on top of the built-in taxonomy" />
      <form onSubmit={create} className="card mb-4 grid gap-2 md:grid-cols-2">
        <input className="input" placeholder="Topic name (e.g. Speculative Decoding)" required value={name} onChange={(e) => setName(e.target.value)} />
        <input className="input" placeholder="Taxonomy path (optional, e.g. technology/ai/llm/inference)" value={path} onChange={(e) => setPath(e.target.value)} />
        <input className="input" placeholder="Keywords, comma separated" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
        <input className="input" placeholder="Description" value={desc} onChange={(e) => setDesc(e.target.value)} />
        <button className="btn-primary md:col-span-2">Create topic</button>
        {msg && <p className="text-sm text-red-500 md:col-span-2">{msg}</p>}
      </form>
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No custom topics yet" />}
      <div className="grid gap-3 md:grid-cols-2">
        {data?.map((t) => (
          <div key={t.id} className="card flex items-start justify-between gap-2">
            <div>
              <div className="font-medium">{t.name}</div>
              {t.taxonomy_path && <div className="font-mono text-xs text-slate-500">{t.taxonomy_path}</div>}
              {t.description && <p className="mt-1 text-sm text-slate-500">{t.description}</p>}
              <div className="mt-1 text-xs text-slate-500">{t.is_custom ? "custom" : "built-in"} · monitoring {t.monitoring_enabled ? "on" : "off"}</div>
            </div>
            {t.is_custom && <button className="btn-ghost text-red-500" onClick={() => remove(t.id)}>Delete</button>}
          </div>
        ))}
      </div>
    </div>
  );
}