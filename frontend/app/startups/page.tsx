"use client";

import { useState } from "react";
import { useApi, Loading, ErrorBox, Empty, PageTitle } from "@/components/ui";
import { fmtDate } from "@/lib/api";

function fmtAmount(usd?: number | null): string {
  if (usd == null) return "undisclosed";
  if (usd >= 1e9) return `$${(usd / 1e9).toFixed(1)}B`;
  if (usd >= 1e6) return `$${(usd / 1e6).toFixed(0)}M`;
  return `$${usd.toLocaleString()}`;
}

const TYPE_COLORS: Record<string, string> = {
  funding: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  acquisition: "bg-purple-100 text-purple-700 dark:bg-purple-950 dark:text-purple-300",
  launch: "bg-sky-100 text-sky-700 dark:bg-sky-950 dark:text-sky-300",
};

export default function StartupsPage() {
  const [type, setType] = useState("");
  const { data, error, loading } = useApi<any[]>(`/api/startups${type ? `?signal_type=${type}` : ""}`, [type]);

  return (
    <div>
      <PageTitle title="Startup Radar" subtitle="Funding, launches and acquisitions — amounts only when explicitly announced" />
      <div className="mb-3 flex gap-1.5">
        {["", "funding", "launch", "acquisition"].map((t) => (
          <button key={t} onClick={() => setType(t)}
            className={`badge ${type === t ? "bg-accent text-white dark:bg-accent-dark" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"}`}>
            {t || "all"}
          </button>
        ))}
      </div>
      {loading && <Loading />}
      {error && <ErrorBox message={error} />}
      {data?.length === 0 && <Empty label="No startup signals detected yet" />}
      <div className="space-y-2">
        {data?.map((s) => (
          <div key={s.id} className="card flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <span className={`badge ${TYPE_COLORS[s.signal_type] || ""}`}>{s.signal_type}</span>
                <span className="font-medium">{s.company || "Unknown company"}</span>
                {s.product && <span className="text-sm text-slate-500">→ {s.product}</span>}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {s.signal_type === "funding" && (
                  <>Amount: <b>{fmtAmount(s.funding_amount_usd)}</b>{s.funding_is_estimate && " (estimate)"} · </>
                )}
                {s.investors?.length > 0 && <>Investors: {s.investors.join(", ")} · </>}
                {fmtDate(s.announced_at)} · confidence {(s.confidence * 100).toFixed(0)}% · {s.extraction_method}
              </div>
            </div>
            <a className="btn-ghost" href={`/discover/article/${s.article_id}`}>Source article →</a>
          </div>
        ))}
      </div>
    </div>
  );
}